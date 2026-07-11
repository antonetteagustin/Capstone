import sqlite3
conn = sqlite3.connect('database.db')
c = conn.cursor()
print(c.execute("SELECT name, grade_levels FROM teacher WHERE name='Lorence'").fetchall())
