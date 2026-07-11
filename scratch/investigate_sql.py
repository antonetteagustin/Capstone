import sqlite3
import json

db_path = "database.db"
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

def q(query, params=()):
    c.execute(query, params)
    return [dict(row) for row in c.fetchall()]

# Section J6
j6 = q("SELECT id, name, grade_level, department, shift FROM section WHERE name = 'J6'")
print("Section J6:", j6)

# MAPEH Grade 7
mapeh = q("SELECT id, name, grade_level, department, duration_mins, meetings_per_week FROM subject WHERE name = 'MAPEH' AND grade_level = '7'")
print("MAPEH:", mapeh)

if mapeh:
    m_id = mapeh[0]['id']
    # teachers
    teachers = q("""
        SELECT u.name, t.grade_levels 
        FROM teacher t 
        JOIN user u ON t.user_id = u.id 
        JOIN teacher_subjects ts ON t.id = ts.teacher_id 
        WHERE ts.subject_id = ?
    """, (m_id,))
    print("Teachers for MAPEH:", teachers)

# Values Education Grade 7
values = q("SELECT id, name, grade_level, department, duration_mins, meetings_per_week FROM subject WHERE name = 'Values Education' AND grade_level = '7'")
print("Values Education:", values)

if values:
    v_id = values[0]['id']
    # teachers
    teachers = q("""
        SELECT u.name, t.grade_levels 
        FROM teacher t 
        JOIN user u ON t.user_id = u.id 
        JOIN teacher_subjects ts ON t.id = ts.teacher_id 
        WHERE ts.subject_id = ?
    """, (v_id,))
    print("Teachers for Values Education:", teachers)

conn.close()
