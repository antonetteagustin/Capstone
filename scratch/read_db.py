import sqlite3

def check_db():
    conn = sqlite3.connect('c:/Users/82XM011NPH/Downloads/June 5/database.db')
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT id, name, requires_lab FROM subject LIMIT 5")
    rows = cur.fetchall()
    print("SUBJECTS IN DB:")
    for row in rows:
        print(f"ID: {row['id']}, Name: {row['name']}, requires_lab: {row['requires_lab']}")
    conn.close()

check_db()
