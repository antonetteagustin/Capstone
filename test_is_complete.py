from app import app, db, is_complete, get_missing_fields
from models import Subject

with app.app_context():
    s_list = Subject.query.filter(Subject.name.in_(['a', 'aa'])).all()
    for s in s_list:
        print(f"Name: {s.name}")
        print(f"  Grade Level DB Value: '{s.grade_level}'")
        print(f"  Missing Fields: {get_missing_fields(s)}")
        print(f"  is_complete returns: {is_complete(s)}")
