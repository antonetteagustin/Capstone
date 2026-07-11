import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute("SELECT name FROM section WHERE adviser_id IS NULL AND grade_level='7'").fetchall())
