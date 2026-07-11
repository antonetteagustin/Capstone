import sys
import os
import json
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Subject, Teacher, Section

with app.app_context():
    print("--- Section J6 ---")
    sec = Section.query.filter_by(name='J6').first()
    print(f"ID={sec.id}, Grade={sec.grade_level}")

    print("\n--- MAPEH Grade 7 ---")
    mapeh = Subject.query.filter_by(name='MAPEH', grade_level='7', department='JHS').first()
    if mapeh:
        print(f"ID={mapeh.id}, Duration={mapeh.duration_mins}, Meetings={mapeh.meetings_per_week}")
        # Find teachers linked to this subject via Teacher.subjects or the relationship
        teachers = Teacher.query.filter(Teacher.subjects.like(f'%{mapeh.name}%')).all()
        # The relationship is many to many, or maybe a comma separated string?
        # Let's check both possibilities.
        print("Teachers by subjects string:")
        for t in teachers:
            print(f" - {t.name} (Grade levels: {t.grade_levels})")
    else:
        print("Not found.")

    print("\n--- Values Education Grade 7 ---")
    values = Subject.query.filter_by(name='Values Education', grade_level='7', department='JHS').first()
    if values:
        print(f"ID={values.id}, Duration={values.duration_mins}, Meetings={values.meetings_per_week}")
        teachers = Teacher.query.filter(Teacher.subjects.like(f'%{values.name}%')).all()
        print("Teachers by subjects string:")
        for t in teachers:
            print(f" - {t.name} (Grade levels: {t.grade_levels})")
    else:
        print("Not found.")

    # Also let's check by subjects relationship if it exists
    print("\nChecking via Teacher.subjects relationship (if it's a many-to-many)...")
    try:
        teachers_mapeh = Teacher.query.filter(Teacher.subjects_rel.any(id=mapeh.id)).all()
        print(f"MAPEH teachers: {[t.name for t in teachers_mapeh]}")
    except Exception as e:
        pass
    
    # Just list all JHS teachers to see if anyone can teach MAPEH or Values
    print("\nAll JHS Teachers:")
    for t in Teacher.query.filter_by(department='JHS').all():
        if 'MAPEH' in (t.subjects or '') or 'Values' in (t.subjects or ''):
            print(f" - {t.name}: Subjects={t.subjects}, Grades={t.grade_levels}")
