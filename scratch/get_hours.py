import sqlite3

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

for t_name in ['Sixteen', 'Twenty']:
    c.execute('SELECT id FROM teacher WHERE name = ?', (t_name,))
    t = c.fetchone()
    
    c.execute('''
        SELECT sec.name as section_name, count(sch.id) as slot_count, sum(s.duration_mins)/60.0 as hours
        FROM schedule sch
        JOIN section sec ON sch.section_id = sec.id
        JOIN subject s ON sch.subject_id = s.id
        WHERE sch.teacher_id = ?
        GROUP BY sec.id
    ''', (t['id'],))
    assigned = c.fetchall()
    
    print(f'--- {t_name} ---')
    total_h = 0
    for r in assigned:
        print(f"Section {r['section_name']}: {r['hours']}h ({r['slot_count']} slots)")
        total_h += r['hours']
    print(f"Total: {total_h}h\n")
