import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute('''
    SELECT sch.run_id, sec.name as section, s.name as subject, COUNT(DISTINCT sch.teacher_id) as teacher_count
    FROM schedule sch
    JOIN subject s ON sch.subject_id = s.id
    JOIN section sec ON sch.section_id = sec.id
    GROUP BY sch.run_id, sch.section_id, sch.subject_id
    HAVING teacher_count > 1
''')
res = c.fetchall()
if res:
    for r in res:
        print(f"Run {r['run_id']} | {r['section']} | {r['subject']} | {r['teacher_count']} teachers")
else:
    print("No split assignments found.")
