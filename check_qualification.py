import sqlite3

conn = sqlite3.connect('database.db')
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

# Get SHS subjects
cursor.execute("SELECT id, name FROM subject WHERE department='SHS' AND name IN ('Gen Bio 2', 'Programming', 'USCP', 'Physcial Science')")
shs_subs = cursor.fetchall()

# Get SHS teachers
cursor.execute("SELECT id, name, subjects, grade_levels, is_active FROM teacher WHERE department IN ('SHS', 'Both')")
shs_teachers = cursor.fetchall()

def is_sub_qualified(teacher, sub_name):
    sub_clean = sub_name.strip()
    t_subs = [s.strip() for s in (teacher['subjects'] or '').split(',')]
    return sub_clean in t_subs

for sub in shs_subs:
    sub_name = sub['name']
    print(f"Subject: {sub_name}")
    qualified_teachers = []
    for t in shs_teachers:
        if is_sub_qualified(t, sub_name):
            qualified_teachers.append(t)
    print(f"  Qualified Teachers: {len(qualified_teachers)}")
    for qt in qualified_teachers:
        print(f"    - {qt['name']} (subjects: {qt['subjects']}, grades: {qt['grade_levels']}, active: {qt['is_active']})")
    
conn.close()
