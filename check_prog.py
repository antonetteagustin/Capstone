import sqlite3
conn = sqlite3.connect('database.db')
conn.row_factory = sqlite3.Row
cur = conn.cursor()
cur.execute("SELECT * FROM subject WHERE name LIKE '%Programming%'")
rows = cur.fetchall()
for r in rows:
    print(dict(r))
    
cur.execute("SELECT * FROM section WHERE track LIKE '%TVL%' OR track LIKE '%ICT%'")
sections = cur.fetchall()
print("Sections:")
for s in sections:
    print(dict(s))
