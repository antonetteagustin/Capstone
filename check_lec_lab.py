import sys
sys.path.append('.')
from app import app
from models import Subject

def run():
    with app.app_context():
        subs = Subject.query.filter(Subject.lab_room_id.isnot(None)).all()
        for s in subs:
            print(f"{s.name}: lec={s.lecture_sessions}, lab={s.lab_sessions}")

if __name__ == '__main__':
    run()
