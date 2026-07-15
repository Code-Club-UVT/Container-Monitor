from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import docker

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