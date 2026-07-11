import sqlite3
import pandas as pd

conn = sqlite3.connect('database.db')
print('=== J27 Section ===')
print(pd.read_sql_query("SELECT * FROM section WHERE name = 'J27'", conn))
print('\n=== J27 Subjects in Curriculum ===')
print(pd.read_sql_query("SELECT * FROM subject WHERE grade_level = 'Grade 10'", conn))
print('\n=== Assigned Teachers for J27 ===')
print(pd.read_sql_query("SELECT * FROM teacher WHERE assigned_sections LIKE '%J27%'", conn))
