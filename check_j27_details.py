import sqlite3
import pandas as pd
conn = sqlite3.connect('database.db')
print('=== J27 Section ===')
print(pd.read_sql_query("SELECT * FROM section WHERE name = 'J27'", conn).T)
print('=== Adviser ===')
print(pd.read_sql_query("SELECT * FROM teacher WHERE id IN (SELECT adviser_id FROM section WHERE name = 'J27')", conn).T)
print('=== Room ===')
print(pd.read_sql_query("SELECT * FROM classroom WHERE id IN (SELECT room_id FROM section WHERE name = 'J27')", conn).T)
