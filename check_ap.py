import sqlite3
conn = sqlite3.connect('database.db')
for r in conn.execute('SELECT name, subjects, grade_levels FROM teacher WHERE name IN ("ThirtySeven", "FortyOne")'):
    print(r)
