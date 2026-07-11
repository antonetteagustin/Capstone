import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Teacher

with app.app_context():
    names = ['FiftySeven', 'SixtyOne', 'FiftyOne', 'FiftyFive']
    teachers = Teacher.query.filter(Teacher.name.in_(names)).all()
    for t in teachers:
        print(f"Teacher: {t.name}")
        print(f"  Subjects: {t.subjects}")
        print(f"  Grades: {t.grade_levels}")
        print(f"  Preferred Days: {t.preferred_days}")
