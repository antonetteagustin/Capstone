from app import app, db
from models import Subject

with app.app_context():
    subs = Subject.query.filter(Subject.name.ilike('%Gen%Chem%')).all()
    for sub in subs:
        print(f'Name: {sub.name}')
        print(f'meetings_per_week: {sub.meetings_per_week}')
        print(f'lecture_sessions: {getattr(sub, "lecture_sessions", None)}')
        print(f'lab_sessions: {getattr(sub, "lab_sessions", None)}')
        print(f'requires_lab: {getattr(sub, "requires_lab", None)}')
        print(f'duration_mins: {sub.duration_mins}')
        print('---')
