import os
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from monitor.database import get_db_connection
import docker
import threading
import time
import asyncio
import re
from monitor.database import get_db_connection, query_logs
from fastapi.responses import PlainTextResponse, JSONResponse

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],             # Permite orice origine (inclusiv "null" sau file://)
    allow_credentials=True,
    allow_methods=["*"],             # Permite GET, POST, OPTIONS etc.
    allow_headers=["*"],             # Permite orice headere
)

client = docker.from_env()

def get_cpu_percent(stats):
    cpu_delta = stats['cpu_stats']['cpu_usage']['total_usage'] - stats['precpu_stats']['cpu_usage']['total_usage']
    system_delta = stats['cpu_stats']['system_cpu_usage'] - stats['precpu_stats']['system_cpu_usage']
    num_cpus = stats['cpu_stats'].get('online_cpus', 1)

    if system_delta > 0 and cpu_delta > 0:
        return (cpu_delta / system_delta) * num_cpus * 100
    return 0.0

def get_health_status(c):
    health = c.attrs.get('State', {}).get('Health', {}).get('Status')
    if health:
        return health.capitalize()

    if c.status == "running":
        return "Running (no healthcheck defined)"
    return c.status.capitalize()

def save_snapshot(container_data: dict):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        query = """
            INSERT INTO containers (id, name, image, status, uptime, last_seen)
            VALUES (%s, %s, %s, %s, %s, NOW())
            ON CONFLICT (id) DO UPDATE 
            SET status = EXCLUDED.status, 
                uptime = EXCLUDED.uptime,
                last_seen = NOW();
        """
        
        image_str = ", ".join(container_data.get("image", [])) if isinstance(container_data.get("image"), list) else str(container_data.get("image", ""))
        
        c.execute(query, (
            container_data["id"][:12], 
            container_data["name"],
            image_str,
            container_data["status"],
            container_data.get("uptime", "N/A")
        ))
        conn.commit()
        c.close()
        conn.close()
    except Exception as e:
        print(f"[DB Error] Nu s-a putut salva snapshot-ul: {e}")

def save_log_line(container_id: str, raw_line: str):
    level = "INFO"
    upper_line = raw_line.upper()
    if "ERROR" in upper_line or "ERR" in upper_line or "EXCEPTION" in upper_line:
        level = "ERROR"
    elif "WARN" in upper_line or "WARNING" in upper_line:
        level = "WARN"
    elif "DEBUG" in upper_line:
        level = "DEBUG"
    try:
        conn = get_db_connection()
        c = conn.cursor()
        query = """
            INSERT INTO logs (container_id, timestamp, level, message, raw_line)
            VALUES (%s, NOW(), %s, %s, %s);
        """
        c.execute(query, (container_id[:12], level, raw_line, raw_line))
        conn.commit()
        c.close()
        conn.close()
    except Exception as e:
        print(f"[Log DB Error] Nu s-a putut salva linia de log: {e}")

def cleanup_old_logs(days: int = 7):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        query = "DELETE FROM logs WHERE timestamp < NOW() - INTERVAL '%s days';"
        c.execute(query, (days,))
        deleted_count = c.rowcount
        conn.commit()
        c.close()
        conn.close()
        print(f"[Log Cleanup] Au fost sterse {deleted_count} loguri mai vechi de {days} zile")
        return deleted_count
    except Exception as e:
        print(f"[Retention Error]: {e}")
        return 0

log_storage = {}

def stream_logs(container):
    log_storage[container.id] = []
    try:
        for line in container.logs(stream=True, follow=True, since=int(time.time())):
            decoded = line.decode('utf-8').strip()
            log_storage[container.id].append(decoded)
            #print(f"[{container.name}] {decoded}")
            save_log_line(container.id[:12], decoded)
    except Exception as e:
        print(f"[{container.name}] stream stopped: {e}")

def start_log_streaming():
    known_ids = set()
    my_container_id = os.getenv("HOSTNAME")

    def watch_for_new_containers():
        while True:
            for c in client.containers.list(all=True):
                if c.status == "running" and c.id not in known_ids and not c.id.startswith(my_container_id):
                    known_ids.add(c.id)

                    entry = {
                        "id": c.id,
                        "name": c.name,
                        "status": c.status.capitalize(),
                        "image": c.image.tags,
                    }
                    save_snapshot(entry)

                    thread = threading.Thread(target=stream_logs, args=(c,), daemon=True)
                    thread.start()
            time.sleep(5)
    watcher = threading.Thread(target=watch_for_new_containers, daemon=True)
    watcher.start()

@app.on_event("startup")
def startup_event():
    start_log_streaming()
    cleanup_old_logs(days=7)


@app.get("/containers")
def list_containers():
    result = []
    for c in client.containers.list(all=True):
        
        status_detail = c.attrs.get('State', {}).get('Status', c.status)
        started_at = c.attrs.get('State', {}).get('StartedAt', '')
        
        entry = {
            "id": c.id,
            "name": c.name,
            "status": c.status.capitalize(),
            "health": get_health_status(c),
            "image": c.image.tags,
            "uptime": f"{status_detail} (started: {started_at[:10]})" if started_at else status_detail
        }
        if c.status == "running":
            stats = c.stats(stream=False)
            entry["memory_mb"] = round(stats['memory_stats']['usage'] / (1024**2), 2)
            entry["cpu_percent"] = round(get_cpu_percent(stats), 2)
        result.append(entry)

        save_snapshot(entry) 
    return result

@app.websocket("/ws/logs/{container_id}")
async def websocket_logs(websocket: WebSocket, container_id: str):
    await websocket.accept()
    last_sent_index = 0
    try:
        while True:
            if container_id in log_storage:
                current_logs = log_storage[container_id]
                new_lines = current_logs[last_sent_index:]
                for log in new_lines:
                    await websocket.send_text(log)
                last_sent_index =len(current_logs)
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        print(f"WebSocket disconnected for container {container_id}")

@app.delete("/logs/retention")
def trigger_retention(days: int=7):
    deleted = cleanup_old_logs(days=days)
    

@app.get("/containers/{container_id}")
def get_container_details(container_id: str):
    try:
        c = client.containers.get(container_id)
    except docker.errors.NotFound:
        raise HTTPException(status_code=404, detail="Containerul specificat nu a fost gasit")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
    attrs = c.attrs

    raw_env = attrs.get('Config', {}).get('Env', [])
    filtered_env = []
    sensitive_keywords = ["password", "secret", "key", "token", "pwd", "auth", "postgres_db"]

    for env_var in raw_env:
        if "=" in env_var:
            key, val = env_var.split("=", 1)
            if any(kw in key.lower() for kw in sensitive_keywords):
                filtered_env.append(f"{key}=*********")
            else:
                filtered_env.append(env_var)
        else:
            filtered_env.append(env_var)
    
    ports = attrs.get('NetworkSettings', {}).get('Ports', {})

    mounts = attrs.get("Mounts", [])
    volumes = []
    for m in mounts:
        volumes.append({
            "source": m.get("Source"),
            "destination" : m.get("Destination"),
            "mode": m.get("Mode"),
            "rw": m.get("RW"),
        })
    
    networks = attrs.get('NetworkSettings', {}).get('Networks', {})
    network_info = {}
    for net_name, net_data in networks.items():
        network_info[net_name] = {
            "ip_address" : net_data.get("IPAddress"),
            "gateway" : net_data.get("Gateway"),
            "mac_address" : net_data.get("MacAddress"),
        }
    return{
        "id": c.id,
        "name": c.name,
        "status": c.status.capitalize(),
        "health": get_health_status(c),
        "image": c.image.tags,
        "env_vars": filtered_env,
        "ports": ports,
        "volumes": volumes,
        "networks": network_info
    }


@app.get("/logs")
def get_filtered_logs(
    container_id: str = None,
    level: str = None,
    search: str = None,
    start_time: str = None,
    end_time: str = None,
):
    logs = query_logs(
        container_id=container_id,
        level=level,
        search=search,
        start_time=start_time,
        end_time=end_time,
    )
    return {"count": len(logs), "logs": logs}


@app.get("/logs/export")
def export_logs(
    container_id: str = None,
    level: str = None,
    search: str = None,
    start_time: str = None,
    end_time: str = None,
    format: str = "json",
):
    logs = query_logs(
        container_id=container_id,
        level=level,
        search=search,
        start_time=start_time,
        end_time=end_time,
        limit=5000,
    )

    container_name = "all-containers"
    if container_id:
        try:
            c = client.containers.get(container_id)
            container_name = c.name
        except Exception:
            container_name = container_id

    timestamp_str = time.strftime("%Y%m%d-%H%M%S")
    safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', container_name)

    if format == "text":
        header_lines = [
            f"Export logs - {container_name}",
            f"ID Container: {container_id or 'toate containerele'}",
            f"Filtre aplicate: level={level or '-'}, search={search or '-'}, start={start_time or '-'}, end={end_time or '-'}",
            f"Generat la: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            "-" * 50,
        ]
        log_lines = [f"[{l['timestamp']}] ({l['container_id']}) {l['level']}: {l['message']}" for l in logs]
        content = "\n".join(header_lines + log_lines)

        filename = f"logs_{safe_name}_{timestamp_str}.txt"
        return PlainTextResponse(
            content=content,
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    export_data = {
        "container_name": container_name,
        "container_id": container_id,
        "filters": {
            "level": level,
            "search": search,
            "start_time": start_time,
            "end_time": end_time,
        },
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "logs": logs,
    }

    filename = f"logs_{safe_name}_{timestamp_str}.json"
    return JSONResponse(
        content=export_data,
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@app.get("/logs/{container_id}")
def get_logs(container_id: str):
    if container_id not in log_storage:
        return {"error": "Container not found or logs not available."}
    return {"container_id": container_id, "logs": log_storage[container_id]}
