import sqlite3, json
conn = sqlite3.connect('database.db')
run = conn.execute('SELECT conflict_log FROM schedule_run ORDER BY id DESC LIMIT 1').fetchone()[0]
data = json.loads(run)
sched = data.get('best_solution', [])

sec_gl = {row[0]: row[1] for row in conn.execute('SELECT id, grade_level FROM section')}
sec_names = {row[0]: row[2] for row in conn.execute('SELECT id, grade_level, name FROM section')}
t_names = {row[0]: row[1] for row in conn.execute('SELECT id, name FROM teacher')}

print('Grade 8 AP sections:')
ap_id = conn.execute('SELECT id FROM subject WHERE name="Araling Panlipunan"').fetchone()[0]

found = set()
for s in sched:
    if s.get('subject_id') == ap_id and sec_gl.get(s['section_id']) == "8":
        found.add(f"{sec_names[s['section_id']]} -> {t_names.get(s.get('teacher_id'))}")

for f in sorted(list(found)):
    print(f)
