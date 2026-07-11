import sqlite3
c=sqlite3.connect('database.db')
print(c.execute('SELECT key, value FROM setting WHERE key LIKE "%jhs_special_position%"').fetchall())
