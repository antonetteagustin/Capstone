import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute('''
    SELECT t.name as teacher, s.name as subject, sec.name as section, sch.day_of_week, sch.start_time, sch.end_time
    FROM schedule sch
    JOIN teacher t ON sch.teacher_id = t.id
    JOIN subject s ON sch.subject_id = s.id
    JOIN section sec ON sch.section_id = sec.id
    WHERE sec.name = 'J1' AND s.name = 'Math' AND sch.run_id = (SELECT MAX(run_id) FROM schedule)
    ORDER BY sch.day_of_week
''')
for r in c.fetchall():
    print(f"{r['teacher']} | {r['day_of_week']} | {r['start_time']} - {r['end_time']}")
