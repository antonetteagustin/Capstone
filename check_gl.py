import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute("SELECT name, grade_level FROM section WHERE name IN ('J10', 'J27')").fetchall())
