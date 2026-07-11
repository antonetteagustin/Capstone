import sqlite3
conn = sqlite3.connect('database.db')
for r in conn.execute('SELECT name, grade_levels FROM teacher WHERE name IN ("Sixty", "SixtyFour")'):
    print(r)
