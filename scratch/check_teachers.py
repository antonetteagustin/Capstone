import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Teacher, Subject

with app.app_context():
    # Filipino teachers for Grade 7
    fil = Subject.query.filter_by(name='Filipino', department='JHS').first()
    fil_t = [t for t in Teacher.query.all() if 'Filipino' in (t.subjects or '') and '7' in (t.grade_levels or '')]
    print("Filipino Teachers:")
    for t in fil_t:
        print(f" - {t.name}: Days={t.preferred_days}, MaxHrs={t.max_hours_per_day}, is_active={t.is_active}")
        
    tle = Subject.query.filter_by(name='TLE', department='JHS').first()
    tle_t = [t for t in Teacher.query.all() if 'TLE' in (t.subjects or '') and '7' in (t.grade_levels or '')]
    print("\nTLE Teachers:")
    for t in tle_t:
        print(f" - {t.name}: Days={t.preferred_days}, MaxHrs={t.max_hours_per_day}, is_active={t.is_active}")
