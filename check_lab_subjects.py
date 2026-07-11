import sys
sys.path.append('.')
from app import app
from models import Subject, Classroom

def run():
    with app.app_context():
        subs = Subject.query.filter(Subject.lab_room_id.isnot(None)).all()
        print(f"Subjects with non-null lab_room_id: {len(subs)}")
        for s in subs:
            lab = Classroom.query.get(s.lab_room_id)
            print(f"  - {s.name} ({s.department} {s.grade_level}) -> {lab.name if lab else 'Unknown'} (ID: {s.lab_room_id})")

if __name__ == '__main__':
    run()
