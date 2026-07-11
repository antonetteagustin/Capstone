import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute("SELECT name FROM teacher WHERE name LIKE '%16%' OR name LIKE '%20%' OR name LIKE '%Sixteen%' OR name LIKE '%Twenty%'")
for r in c.fetchall():
    print(r['name'])

conn.close()
