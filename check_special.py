import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute('SELECT key, value FROM setting WHERE key LIKE "%special%" OR key LIKE "%fri%"').fetchall())
