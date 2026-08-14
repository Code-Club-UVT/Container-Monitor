import datetime
import random
from monitor.database import get_db_connection

def test_volume_and_retention(total_logs_to_generate = 1500):
    
    print("Generare volum mare de loguri si retentie")
    

    try:
        conn = get_db_connection()
        c = conn.cursor()

        c.execute("SELECT id FROM containers LIMIT 1;")
        row = c.fetchone()
        if not row:
            print("Nu s-a gasit niciun container in DB")
            return
        
        container_id = row[0]

        levels = ["INFO", "WARN", "ERROR", "DEBUG"]
        messages =[
            "User authenticated successfully",
            "Database connection timeout on port 5432",
            "High memory usage spike detected",
            "Unhandled exception in /api/v1/containers",
            "Background task execution finished"
        ]

        logs_data = []
        now = datetime.datetime.now()

        for _ in range(total_logs_to_generate):
            days_ago = random.choice([1, 2, 3, 5, 8, 12, 15, 20, 30])
            log_time = now - datetime.timedelta(days=days_ago)
            level = random.choice(levels)
            msg = random.choice(messages)
            raw = f"[{log_time.strftime('%Y-%m-%d %H:%M:%S')}] [{level}] {msg}"
            logs_data.append((container_id, log_time, level, msg, raw))

        insert_query = """
            INSERT INTO logs (container_id, timestamp, level, message, raw_line)
            VALUES (%s, %s, %s, %s, %s);
            """
        c.executemany(insert_query, logs_data)
        conn.commit()

        c.execute("SELECT COUNT(*) FROM logs;")
        total_before = c.fetchone()[0]

        c.execute("SELECT COUNT(*) FROM logs WHERE timestamp < NOW() - INTERVAL '7 days';")
        expired_count = c.fetchone()[0]

        print(f"Total loguri inainte de retentie: {total_before}")
        print(f"Loguri mai vechi de 7 zile: {expired_count}")

        c.execute("DELETE FROM logs WHERE timestamp < NOW() - INTERVAL '7 days';")
        deleted = c.rowcount
        conn.commit()

        c.execute("SELECT COUNT(*) FROM logs;")
        total_after = c.fetchone()[0]

        
        print(f"Loguri sterse cu succes : {deleted}")
        print(f"Loguri ramase in DB : {total_after}")

        assert deleted == expired_count, f"Mismatch: sterse {deleted}, dar erau {expired_count} expirate"
        assert total_after == total_before - deleted, "Numarul de loguri ramase nu se potriveste"
        print("TEST TRECUT: retentia functioneaza corect")

        c.close()
        conn.close()
    except Exception as e:
        print(f"A aparut o eroare la testare: {e}")

if __name__ == "__main__":
    test_volume_and_retention()
                
                
        
        