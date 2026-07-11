import sqlite3
import os

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'

conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
c = conn.cursor()

def print_teacher(name):
    print(f"--- {name} ---")
    c.execute("SELECT * FROM teacher WHERE name = ?", (name,))
    t = c.fetchone()
    if t:
        print(f"ID: {t['id']}")
        print(f"Subjects: {t['subjects']}")
        print(f"Grade Levels: {t['grade_levels']}")
        print(f"Department: {t['department']}")
        print(f"Max Hours: {t['max_hours_per_day']}")
        
        # Advisory
        c.execute("SELECT * FROM section WHERE adviser_id = ?", (t['id'],))
        adv = c.fetchone()
        if adv:
            print(f"Advisory Section: {adv['name']} (Grade {adv['grade_level']})")
        else:
            print("Advisory Section: None")
            
        # Get assigned sections and subjects
        c.execute("""
            SELECT s.name as subject_name, sec.name as section_name, sec.grade_level
            FROM schedule sch
            JOIN subject s ON sch.subject_id = s.id
            JOIN section sec ON sch.section_id = sec.id
            WHERE sch.teacher_id = ?
            GROUP BY s.id, sec.id
        """, (t['id'],))
        assigned = c.fetchall()
        print("Assigned Sections/Subjects:")
        for r in assigned:
            print(f"  - {r['subject_name']} | Section {r['section_name']} (Grade {r['grade_level']})")
    else:
        print("Teacher not found")
    print()

print_teacher('Sixteen')
print_teacher('Twenty')

conn.close()
