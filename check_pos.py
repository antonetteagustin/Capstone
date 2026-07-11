import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute("SELECT value FROM setting WHERE key='jhs_special_position'").fetchone())
