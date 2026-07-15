import os
import psycopg2

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://monitor_user:monitor_password@db:5432/container_monitor")

def get_db_connection():
    conn = psycopg2.connect(DATABASE_URL)
    return conn