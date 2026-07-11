from app import app, db
from models import Subject

def test():
    with app.app_context():
        # Let's find subjects where is_tle_specialization == True
        tle_subjects = Subject.query.filter_by(is_tle_specialization=True).all()
        print(f"Found {len(tle_subjects)} TLE subjects.")
        for s in tle_subjects:
            print(f"ID {s.id}: {s.name}, req_lab: {s.requires_lab}, is_tle: {s.is_tle_specialization}")

if __name__ == '__main__':
    test()
