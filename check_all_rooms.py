import sys
sys.path.append('.')
from app import app
from models import Classroom

def run():
    with app.app_context():
        rooms = Classroom.query.all()
        for r in rooms:
            print(f"ID: {r.id}, Name: {r.name}, Type: {r.room_type}")

if __name__ == '__main__':
    run()
