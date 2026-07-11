from app import app, db
from models import Subject

with app.app_context():
    subjects = Subject.query.filter_by(grade_level='N/A').all()
    print(f"Found {len(subjects)} subjects with grade_level='N/A'")
    for s in subjects:
        print(f"Name: {s.name}")
        print(f"  Department: {s.department}")
        print(f"  Category: {s.category}")
        print(f"  Data Status: {s.data_status}")
        
    subjects_empty = Subject.query.filter((Subject.grade_level == '') | (Subject.grade_level == None)).all()
    print(f"\nFound {len(subjects_empty)} subjects with empty/null grade_level")
    for s in subjects_empty:
        print(f"Name: {s.name}")
        print(f"  Department: {s.department}")
        print(f"  Category: {s.category}")
        print(f"  Data Status: {s.data_status}")
