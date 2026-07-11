import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute('''
    SELECT sch.run_id, count(sch.id) as cnt
    FROM schedule sch
    GROUP BY sch.run_id
''')
for r in c.fetchall():
    print(f"Run {r['run_id']}: {r['cnt']} entries")
