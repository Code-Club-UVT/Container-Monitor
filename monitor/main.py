from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import docker
import threading
import time
import asyncio

app = FastAPI()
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
       print(f"[DB PLACEHOLDER] Would save: {container_data}")

log_storage = {}

def stream_logs(container):
    log_storage[container.id] = []
    try:
        for line in container.logs(stream=True, follow=True, since=int(time.time())):
            decoded = line.decode('utf-8').strip()
            log_storage[container.id].append(decoded)
            #print(f"[{container.name}] {decoded}")
    except Exception as e:
        print(f"[{container.name}] stream stopped: {e}")

def start_log_streaming():
    for c in client.containers.list(all=True):
        if c.status == "running":
            thread = threading.Thread(target = stream_logs, args=(c, ), daemon=True)
            thread.start()

@app.on_event("startup")
def startup_event():
    start_log_streaming()

@app.get("/containers")
def list_containers():
    result = []
    for c in client.containers.list(all=True):
        entry = {
            "id": c.id,
            "name": c.name,
            "status": c.status.capitalize(),
            "health": get_health_status(c),
            "image": c.image.tags,
        }
        if c.status == "running":
            stats = c.stats(stream=False)
            entry["memory_mb"] = round(stats['memory_stats']['usage'] / (1024**2), 2)
            entry["cpu_percent"] = round(get_cpu_percent(stats), 2)
        result.append(entry)
        save_snapshot(entry)
    return result

@app.get("/logs/{container_id}")
def get_logs(container_id: str):
    if container_id not in log_storage:
        return {"error": "Container not found or logs not available."}
    return {"container_id": container_id, "logs": log_storage[container_id]}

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