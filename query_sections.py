import sqlite3
import pandas as pd

conn = sqlite3.connect('database.db')

q = """
SELECT s.name as sec_name, s.grade_level, s.track, su.name as sub_name 
FROM section s 
JOIN curriculum c ON c.grade_level=s.grade_level AND c.track=s.track 
JOIN subject su ON su.id=c.subject_id 
WHERE s.department='SHS' AND su.name IN ('Gen Bio 2', 'Programming', 'USCP', 'Physcial Science')
"""
df = pd.read_sql_query(q, conn)
print(df.to_string())

conn.close()
