import os
import psycopg2

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://monitor_user:monitor_password@db:5432/container_monitor")

def get_db_connection():
    conn = psycopg2.connect(DATABASE_URL)
    return conn

def query_logs(container_id: str = None, level: str = None, search: str = None, start_time: str = None, end_time: str = None, limit: int = 500):
    try:
        conn = get_db_connection()
        c = conn.cursor()

        query = "SELECT container_id, timestamp, level, message FROM logs WHERE 1=1"
        params = []

        if container_id:
            query += " AND container_id = %s"
            params.append(container_id[:12])

        if level:
            query += " AND level = %s"
            params.append(level.upper())

        if search:
            query += " AND message ILIKE %s"
            params.append(f"%{search}%")

        if start_time:
            query += " AND timestamp >= %s"
            params.append(start_time)

        if end_time:
            query += " AND timestamp <= %s"
            params.append(end_time)

        query += " ORDER BY timestamp DESC LIMIT %s"
        params.append(limit)

        c.execute(query, tuple(params))
        rows = c.fetchall()
        c.close()
        conn.close()

        return [
            {"container_id": r[0], "timestamp": r[1].isoformat(), "level": r[2], "message": r[3]}
            for r in rows
        ]
    except Exception as e:
        print(f"[Query Error]: {e}")
        return []