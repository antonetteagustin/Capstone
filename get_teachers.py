import sqlite3
conn = sqlite3.connect('database.db')
c = conn.cursor()
print("Jaden:")
print(c.execute("SELECT name, grade_levels, department, is_hybrid FROM teacher WHERE name='Jaden'").fetchall())
print("Ci N:")
print(c.execute("SELECT name, grade_levels, department, is_hybrid FROM teacher WHERE name='Ci N'").fetchall())
