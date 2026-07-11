import sqlite3

conn = sqlite3.connect('database.db')
cursor = conn.cursor()

cursor.execute("SELECT name, grade_level FROM section WHERE name IN ('S9','S10','S11','S12','S13','S14','S15','S16')")
print(cursor.fetchall())

conn.close()
