import sqlite3

def run():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT id, conflicts, conflict_log FROM schedule_run WHERE id = 3")
    row = c.fetchone()
    if row:
        print(f"Run ID: {row[0]}")
        print(f"Conflicts: {row[1]}")
        print(f"Log: {row[2]}")
    else:
        print("Run ID 3 not found.")
    conn.close()

if __name__ == '__main__':
    run()
