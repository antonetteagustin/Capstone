import sqlite3
c = sqlite3.connect('database.db')
print(c.execute("SELECT id, name FROM subject WHERE name LIKE 'Phys%'").fetchall())
