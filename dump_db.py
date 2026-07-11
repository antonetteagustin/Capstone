import sqlite3
import pandas as pd

conn = sqlite3.connect('database.db')

print("=== SHS Subjects ===")
df_sub = pd.read_sql_query("SELECT id, name, department, grade_level, track FROM subject WHERE department='SHS'", conn)
print(df_sub.to_string())

print("\n=== SHS Teachers ===")
df_t = pd.read_sql_query("SELECT id, name, department, subjects, is_active FROM teacher WHERE department IN ('SHS', 'Both')", conn)
print(df_t.to_string())

conn.close()
