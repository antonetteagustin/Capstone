import sqlite3
import json

conn = sqlite3.connect("database.db")
c = conn.cursor()
c.execute("SELECT key, value FROM setting")
settings = dict(c.fetchall())
conn.close()
for k, v in settings.items():
    if k.startswith('jhs_'):
        print(f"{k}: {v}")
