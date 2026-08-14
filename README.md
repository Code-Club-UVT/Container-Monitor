# Container Health Monitor + Log Aggregator

A monitoring tool, itself running as a container, that discovers and displays the health of every container running on the same Docker network, alongside a unified view for browsing and searching their logs.

**Team:** Denisa Irimia, Carla Ștefanov

## Features

- **Container Discovery & Health** — auto-detects all containers on the Docker network, shows status/uptime/CPU/memory, health derived from native Docker healthchecks with a fallback liveness check.
- **Log Aggregation** — real-time log streaming per container via WebSocket live-tail, plus historical browsing with filters (container, log level, search term, time range) and a 7-day retention policy.
- **Log Export** — download filtered logs as JSON or plain text, respecting whatever filters are active.
- **Alerting** — detects three event types per container: becoming unhealthy, unexpected restart, and crash/stop. Events are logged and stored in `alert_events`, ready to be consumed by an email-sending service (not included — see Known Limitations). Recipient list is manageable via the UI.
- **Historical Metrics** — CPU/memory/health snapshots collected every 30s, viewable as trend charts over 1h / 24h / 7d ranges, with automatic hourly averaging for the 7-day view and a retention cleanup job.

## Architecture

- **`monitor`** — FastAPI backend (Python), talks to the Docker Engine API via the mounted Docker socket (`/var/run/docker.sock`) to discover and inspect sibling containers. Runs three background threads: log streaming, metrics collection, and alert-event detection.
- **`db`** — PostgreSQL 15, stores container metadata, logs, metrics history, alert events, and alert recipients.
- **`frontend`** — static HTML/CSS/JS served via nginx, talks to the backend over REST + WebSocket.

## Running the project

```bash
docker compose up --build
```

This starts all three services. The frontend is available at `http://localhost:5500`, the API at `http://localhost:8000` (interactive docs at `http://localhost:8000/docs`).


## API Endpoints

| Endpoint | Description |
|---|---|
| `GET /containers` | List all containers with status, health, CPU/memory |
| `GET /containers/{id}` | Full detail: env vars (secrets filtered), ports, volumes, networks |
| `GET /containers/{id}/metrics?range=1h\|24h\|7d` | Historical CPU/memory metrics |
| `GET /logs?container_id=&level=&search=&start_time=&end_time=` | Filtered historical logs |
| `GET /logs/export?...&format=json\|text` | Export filtered logs as a download |
| `WS /ws/logs/{id}` | Live log stream for a container |
| `GET /alerts/recipients` / `POST` / `DELETE /{id}` | Manage alert recipient emails |
| `GET /alerts/events` | Recent alert events (unhealthy/restarted/crashed) |
| `DELETE /logs/retention?days=` / `DELETE /metrics/retention?days=` | Manually trigger retention cleanup |

## Known Limitations

- Log search uses SQL `ILIKE`, not a dedicated full-text search index — fine at this data scale, would need `tsvector`/`pg_trgm` to scale further.