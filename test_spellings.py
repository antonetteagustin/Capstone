import sqlite3
c = sqlite3.connect('database.db')
print("Subject table:")
print(c.execute("SELECT id, name FROM subject WHERE name LIKE '%Phys%'").fetchall())
print("Teacher table:")
print(c.execute("SELECT name, subjects FROM teacher WHERE name='Lorence'").fetchall())
