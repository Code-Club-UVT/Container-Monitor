import os
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
import docker
import threading
import time
import asyncio
import re
from monitor.database import get_db_connection, query_logs
from fastapi.responses import PlainTextResponse, JSONResponse
from pydantic import BaseModel, EmailStr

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

def save_metric_snapshot(container_id: str, cpu_percent: float, memory_mb: float, status: str, container_name: str = "Unknown"):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        
        short_id = container_id[:12]
        
        # 1. Ne asigurăm că există containerul în tabelul 'containers' pentru a nu stârni eroarea de Foreign Key
        query_ensure_container = """
            INSERT INTO containers (id, name, image, status, uptime, last_seen)
            VALUES (%s, %s, 'unknown', %s, 'Running', NOW())
            ON CONFLICT (id) DO UPDATE 
            SET status = EXCLUDED.status, 
                last_seen = NOW();
        """
        c.execute(query_ensure_container, (short_id, container_name, status))
        
        # 2. Inserăm metricile istorice
        query_metrics = """
            INSERT INTO container_metrics (container_id, cpu_percent, memory_mb, status, timestamp)
            VALUES (%s, %s, %s, %s, NOW());
        """
        c.execute(query_metrics, (short_id, cpu_percent, memory_mb, status))
        
        conn.commit()
        c.close()
        conn.close()
        print(f"[Metrics Success] Salvat pentru {short_id} ({container_name}): CPU {cpu_percent}%, RAM {memory_mb}MB")
    except Exception as e:
        print(f"[Metrics DB Error] Nu s-au putut salva metricile pentru {container_id[:12]}: {e}")

container_state_cache = {}

def save_alert_event(container_id: str, container_name: str, event_type: str, message: str):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO alert_events (container_id, container_name, event_type, message, timestamp)
            VALUES (%s, %s, %s, %s, NOW());
            """,
            (container_id[:12], container_name, event_type, message)
        )
        conn.commit()
        c.close()
        conn.close()
        print(f"[ALERT] {event_type.upper()} — {message}")
    except Exception as e:
        print(f"[Alert DB Error] Nu s-a putut salva evenimentul de alerta: {e}")

def check_container_transitions(c, my_container_id):
    if c.id.startswith(my_container_id):
        return

    current_status = c.status
    current_health = get_health_status(c)
    restart_count = c.attrs.get('RestartCount', 0)
    started_at = c.attrs.get('State', {}).get('StartedAt')

    prev = container_state_cache.get(c.id)

    if prev is not None:
        if "unhealthy" in current_health.lower() and "unhealthy" not in prev["health"].lower():
            save_alert_event(c.id, c.name, "unhealthy", f"Container {c.name} became unhealthy")

        if prev["status"] == "running" and current_status in ("exited", "dead"):
            save_alert_event(c.id, c.name, "crashed", f"Container {c.name} stopped unexpectedly (status: {current_status})")

        if restart_count > prev["restart_count"]:
            save_alert_event(c.id, c.name, "restarted", f"Container {c.name} restarted automatically (restart count {prev['restart_count']} -> {restart_count})")
        elif started_at != prev["started_at"] and current_status == "running" and prev["status"] == "running":
            save_alert_event(c.id, c.name, "restarted", f"Container {c.name} restarted")

    container_state_cache[c.id] = {
        "status": current_status,
        "health": current_health,
        "restart_count": restart_count,
        "started_at": started_at,
    }

def start_alert_detection(interval_seconds: int = 10):
    def detect_loop():
        my_container_id = os.getenv("HOSTNAME")
        time.sleep(5)
        print("[Alert Worker] Am pornit detectarea evenimentelor")
        while True:
            try:
                for c in client.containers.list(all=True):
                    check_container_transitions(c, my_container_id)
            except Exception as e:
                print(f"[Alert Worker Error]: {e}")
            time.sleep(interval_seconds)

    thread = threading.Thread(target=detect_loop, daemon=True)
    thread.start()

def start_metrics_collection(interval_seconds: int = 30):
    def collect_loop():
        time.sleep(5)
        print("[Metrics Worker] Am pornit colectarea de metrici")
        
        while True:
            try:
                running_containers = client.containers.list(filters={"status": "running"})
                for c in running_containers:
                    try:
                        stats = c.stats(stream=False)
                        mem_mb = round(stats['memory_stats']['usage'] / (1024**2), 2)
                        cpu_pct = round(get_cpu_percent(stats), 2)
                        save_metric_snapshot(c.id, cpu_pct, mem_mb, c.status.capitalize(), c.name)
                    except Exception as err:
                        print(f"[Metrics Error] Eroare cititre statistici container {c.name}: {err}")
            except Exception as e:
                print(f"[Metrics Worker Error]: {e}")
            time.sleep(interval_seconds)

    thread = threading.Thread(target=collect_loop, daemon=True)
    thread.start()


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
        # Modificare 1: Sintaxa corectata pentru SQL INTERVAL
        query = "DELETE FROM logs WHERE timestamp < NOW() - (%s || ' days')::INTERVAL;"
        c.execute(query, (str(days),))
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

def stream_logs(container, known_ids):
    log_storage[container.id] = []
    try:
        for line in container.logs(stream=True, follow=True, since=int(time.time())):
            decoded = line.decode('utf-8').strip()
            log_storage[container.id].append(decoded)
            save_log_line(container.id[:12], decoded)
    except Exception as e:
        print(f"[{container.name}] stream stopped: {e}")
    finally:
        known_ids.discard(container.id)
        print(f"[{container.name}] removed from known_ids — will be picked up again if it restarts")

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

                    thread = threading.Thread(target=stream_logs, args=(c, known_ids), daemon=True)
                    thread.start()
            time.sleep(5)
    watcher = threading.Thread(target=watch_for_new_containers, daemon=True)
    watcher.start()

@app.on_event("startup")
def startup_event():
    start_log_streaming()
    cleanup_old_logs(days=7)
    cleanup_old_metrics(days=7)
    start_metrics_collection(interval_seconds=30)
    start_alert_detection(interval_seconds=10)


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

@app.get("/alerts/events")
def get_alert_events(limit: int = 50):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute(
            "SELECT id, container_id, container_name, event_type, message, timestamp, sent FROM alert_events ORDER BY timestamp DESC LIMIT %s;",
            (limit,)
        )
        rows = c.fetchall()
        c.close()
        conn.close()
        return [
            {
                "id": r[0], "container_id": r[1], "container_name": r[2],
                "event_type": r[3], "message": r[4], "timestamp": str(r[5]), "sent": r[6]
            }
            for r in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Eroare la citirea evenimentelor: {str(e)}")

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
                last_sent_index = len(current_logs)
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        print(f"WebSocket disconnected for container {container_id}")

@app.delete("/logs/retention")
def trigger_retention(days: int = 7):
    deleted = cleanup_old_logs(days=days)
    return {"deleted_count": deleted}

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
            "destination": m.get("Destination"),
            "mode": m.get("Mode"),
            "rw": m.get("RW"),
        })
    
    networks = attrs.get('NetworkSettings', {}).get('Networks', {})
    network_info = {}
    for net_name, net_data in networks.items():
        network_info[net_name] = {
            "ip_address": net_data.get("IPAddress"),
            "gateway": net_data.get("Gateway"),
            "mac_address": net_data.get("MacAddress"),
        }
    return {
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

class RecipientCreate(BaseModel):
    email: EmailStr

@app.get("/alerts/recipients")
def get_recipients():
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("SELECT id, email, created_at FROM alert_recipients ORDER BY id ASC;")
        rows = c.fetchall()
        c.close()
        conn.close()

        return [{"id": r[0], "email": r[1], "created_at": str(r[2])} for r in rows]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Eroare DB: {str(e)}")

@app.post("/alerts/recipients", status_code=201)
def add_recipient(data: RecipientCreate):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("INSERT INTO alert_recipients (email) VALUES (%s) RETURNING id, created_at;", (data.email,))
        new_row = c.fetchone()
        conn.commit()
        c.close()
        conn.close()

        return {
            "id": new_row[0],
            "email": data.email,
            "created_at": str(new_row[1]),
            "message": "Destinatar adaugat cu succes."
        }
    except Exception as e:
        if "unique constraint" in str(e).lower() or "duplicate key" in str(e).lower():
            raise HTTPException(status_code=400, detail="Aceasta adresa de e-mail exista deja in lista")
        raise HTTPException(status_code=500, detail=f"Eroare la salvare: {str(e)}")

@app.delete("/alerts/recipients/{recipient_id}")
def delete_recipient(recipient_id: int):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("DELETE FROM alert_recipients WHERE id = %s;", (recipient_id,))
        deleted_count = c.rowcount
        conn.commit()
        c.close()
        conn.close()

        if deleted_count == 0:
            raise HTTPException(status_code=404, detail="Destinatarul nu a fost gasit")
        return {"message": "Destinatar sters cu succes."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Eroare la stergere: {str(e)}")

@app.get("/containers/{container_id}/metrics")
def get_container_metrics_history(container_id: str, range: str = "1h"):
    short_id = container_id[:12]

    interval_map = {
        "1h": "1 hour",
        "24h": "24 hours",
        "7d" : "7 days"
    }
    sql_interval = interval_map.get(range, "1 hour")

    try:
        conn = get_db_connection()
        c = conn.cursor()

        if range == "7d":
            query = """
                SELECT
                    date_trunc('hour', timestamp) AS time_bucket,
                    ROUND(AVG(cpu_percent)::numeric, 2) AS cpu_percent,
                    ROUND(AVG(memory_mb)::numeric, 2) AS memory_mb
                FROM container_metrics
                WHERE container_id = %s AND timestamp >= NOW() - INTERVAL '7 days'
                GROUP BY time_bucket
                ORDER BY time_bucket ASC;
            """
        else:
            query = f"""
                SELECT timestamp, cpu_percent, memory_mb
                FROM container_metrics
                WHERE container_id = %s AND timestamp >= NOW() - INTERVAL '{sql_interval}'
                ORDER BY timestamp ASC;
            """

        c.execute(query, (short_id,))
        rows = c.fetchall()
        c.close()
        conn.close()

        result = [
            {
                "timestamp": str(r[0]),
                "cpu_percent": float(r[1]) if r[1] is not None else 0.0,
                "memory_mb": float(r[2]) if r[2] is not None else 0.0
            }
            for r in rows
        ]
        
        return result

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Eroare la citirea metricilor: {str(e)}")

def cleanup_old_metrics(days: int = 7):
    try:
        conn = get_db_connection()
        c = conn.cursor()
        # Modificare 2: Sintaxa corectata pentru SQL INTERVAL
        query = "DELETE FROM container_metrics WHERE timestamp < NOW() - (%s || ' days')::INTERVAL;"
        c.execute(query, (str(days),))
        deleted_count = c.rowcount
        conn.commit()
        c.close()
        conn.close()
        print(f"[Metrics Cleanup] Au fost sterse {deleted_count} inregistrari de metrici mai vechi de {days} zile")
        return deleted_count
    except Exception as e:
        print(f"[Metrics Retention Error]: {e}")
        return 0

@app.delete("/metrics/retention")
def trigger_metrics_retention(days: int = 7):
    deleted = cleanup_old_metrics(days=days)
    return {"deleted_count": deleted}