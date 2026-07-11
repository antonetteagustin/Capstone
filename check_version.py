from app import app, db
from models import Subject

def test():
    with app.app_context():
        for name in ['Animal Production', 'ICT', 'Food and Beverages']:
            subj = Subject.query.filter_by(name=name).first()
            if subj:
                print(f"[{name}] is_tle_specialization={subj.is_tle_specialization}, data_version={subj.data_version}")

if __name__ == '__main__':
    test()
