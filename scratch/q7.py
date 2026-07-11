import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute('''
    SELECT sch.run_id, t.name as teacher, sec.name as section, s.name as subject, 
           COUNT(sch.id) as meetings, SUM(s.duration_mins)/60.0 as hours
    FROM schedule sch
    JOIN teacher t ON sch.teacher_id = t.id
    JOIN subject s ON sch.subject_id = s.id
    JOIN section sec ON sch.section_id = sec.id
    WHERE t.name IN ('Sixteen', 'Twenty')
    GROUP BY sch.run_id, t.name, sec.name, s.name
    ORDER BY sch.run_id DESC, t.name, sec.name
''')
res = c.fetchall()

import itertools
for run_id, group in itertools.groupby(res, key=lambda x: x['run_id']):
    print(f"=== RUN {run_id} ===")
    rows = list(group)
    for t_name in ['Sixteen', 'Twenty']:
        t_rows = [r for r in rows if r['teacher'] == t_name]
        if not t_rows: continue
        print(f"Teacher {t_name}:")
        tot_h = 0
        tot_s = len(set(r['section'] for r in t_rows))
        for r in t_rows:
            print(f"  - Section {r['section']} | {r['subject']} | {r['meetings']} meetings | {r['hours']:.1f}h")
            tot_h += r['hours']
        print(f"  Total: {tot_h:.1f}h | {tot_s} sections\n")
