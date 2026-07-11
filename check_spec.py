import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute("SELECT key, value FROM setting WHERE key LIKE 'jhs_special_%'").fetchall())
