from app import app, db
from models import Subject

with app.app_context():
    subjects = Subject.query.filter((Subject.grade_level == '') | (Subject.grade_level == None)).all()
    for s in subjects:
        print(f"Name: {s.name}")
        print(f"  is_system: {s.is_system}")
        print(f"  is_tle_specialization: {s.is_tle_specialization}")
        print(f"  grade_level: '{s.grade_level}'")
        print(f"  data_status: {s.data_status}")
