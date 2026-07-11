import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute("SELECT name, preferred_days FROM teacher WHERE preferred_days != 'Mon-Fri'").fetchall())
