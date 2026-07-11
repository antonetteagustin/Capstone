import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute("SELECT * FROM setting WHERE key LIKE 'jhs_pm_grade_%'").fetchall())
