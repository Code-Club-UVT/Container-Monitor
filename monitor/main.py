from fastapi import FastAPI
import docker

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
    return result