import sqlite3
conn = sqlite3.connect('database.db')
conn.row_factory = sqlite3.Row
cur = conn.cursor()

cur.execute("SELECT * FROM teacher WHERE subjects LIKE '%Programming%'")
rows = cur.fetchall()
print("Teachers for Programming:")
for r in rows:
    print(dict(r))

cur.execute("SELECT * FROM classroom WHERE id = 44")
rows = cur.fetchall()
print("Room 44:")
for r in rows:
    print(dict(r))
