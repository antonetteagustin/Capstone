import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Subject, Teacher, Section

with app.app_context():
    # Number of Grade 7 Sections
    g7_sections = Section.query.filter(Section.grade_level.like('%7%'), Section.department == 'JHS').all()
    print(f"Total Grade 7 Sections: {len(g7_sections)}")
    
    # Teachers for Grade 7 MAPEH
    mapeh_teachers = []
    for t in Teacher.query.filter_by(department='JHS', is_active=True).all():
        if t.subjects and 'MAPEH' in t.subjects:
            if t.grade_levels and '7' in t.grade_levels.split(','):
                mapeh_teachers.append(t)
                
    # Teachers for Grade 7 Values
    values_teachers = []
    for t in Teacher.query.filter_by(department='JHS', is_active=True).all():
        if t.subjects and 'Values Education' in t.subjects:
            if t.grade_levels and '7' in t.grade_levels.split(','):
                values_teachers.append(t)

    print(f"Total Grade 7 MAPEH Teachers: {len(mapeh_teachers)}")
    for t in mapeh_teachers:
        print(f" - {t.name}, max hours/day: {t.max_hours_per_day}")

    print(f"Total Grade 7 Values Education Teachers: {len(values_teachers)}")
    for t in values_teachers:
        print(f" - {t.name}, max hours/day: {t.max_hours_per_day}")
        
