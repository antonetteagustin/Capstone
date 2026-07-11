import sqlite3
conn = sqlite3.connect('database.db')
cursor = conn.cursor()
for r in cursor.execute("SELECT id, name, is_section_a FROM section WHERE name='J27' OR name='J28' OR name='J16' OR name='J11'"):
    print(r)
