import sys
sys.path.append('.')
from app import app
from models import Subject, Classroom, Section

def run():
    with app.app_context():
        # Check Programming subject
        sub = Subject.query.filter(Subject.name.ilike('%Programming%'), Subject.department=='SHS').first()
        if sub:
            print(f"Subject: {sub.name}")
            print(f"  Requires Lab: {sub.requires_lab}")
            print(f"  Lab Room ID: {sub.lab_room_id}")
            if sub.lab_room_id:
                lab = Classroom.query.get(sub.lab_room_id)
                print(f"  Configured Lab Room: {lab.name if lab else 'None'}")
        else:
            print("Programming subject not found.")

        # Check all Lab rooms
        labs = Classroom.query.filter_by(room_type='LAB').all()
        print("\nLab Rooms:")
        for l in labs:
            print(f"  {l.id}: {l.name}")

if __name__ == '__main__':
    run()
