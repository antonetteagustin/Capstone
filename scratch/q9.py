import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute("SELECT id, name, grade_level, department, is_section_a FROM section WHERE name IN ('J1', 'J2', 'J3', 'J4')")
for r in c.fetchall():
    print(dict(r))
