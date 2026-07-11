import sqlite3; import pandas as pd; conn = sqlite3.connect('database.db')
runs = pd.read_sql_query("SELECT id, created_at, conflicts, is_active FROM schedule_run ORDER BY id DESC LIMIT 5", conn)
print(runs)
