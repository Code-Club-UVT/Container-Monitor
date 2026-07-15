import datetime
import sys
from monitor.database import get_db_connection

def seed_database():
   
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

       
        cur.execute("DELETE FROM containers;")
        conn.commit()

        
        fake_containers = [
            ("fe831b1c7c10", "app-frontend-test", "node:18-alpine", "Running", "Up 2 hours", datetime.datetime.now()),
            ("a1b2c3d4e5f6", "app-database-test", "postgres:15", "Running", "Up 5 hours", datetime.datetime.now()),
            ("998877665544", "old-legacy-service", "ubuntu:18.04", "Exited", "Exited (0) 3 days ago", datetime.datetime.now())
        ]

       
        print(f" {len(fake_containers)} ")
        insert_query = """
        INSERT INTO containers (id, name, image, status, uptime, last_seen)
        VALUES (%s, %s, %s, %s, %s, %s);
        """
        cur.executemany(insert_query, fake_containers)
        conn.commit()
        
        cur.execute("SELECT id, name, image, status, uptime FROM containers;")
        rows = cur.fetchall()
        
        if not rows:
            print("Tabela este goală!")
        else:
            print(f"\nRandurile salvate acum in DB sunt ({len(rows)} în total):")
            for row in rows:
                print(f" - [ID: {row[0]}] Nume: {row[1]} | Imagine: {row[2]} | Status: {row[3]} | Uptime: {row[4]}")

        cur.close()
    except Exception as e:
        print(f"A apărut o eroare în timpul rulării: {e}", file=sys.stderr)
    finally:
        if conn is not None:
            conn.close()
            

if __name__ == "__main__":
    seed_database()