import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute("SELECT id, name FROM section WHERE name IN ('J1', 'J2', 'J3', 'J4')")
for r in c.fetchall(): print(r['id'], r['name'])

c.execute("SELECT id, name FROM teacher WHERE name IN ('Sixteen', 'Twenty')")
for r in c.fetchall(): print(r['id'], r['name'])
