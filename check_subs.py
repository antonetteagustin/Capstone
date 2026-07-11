from app import app
from models import Subject

with app.app_context():
    subs = Subject.query.filter(Subject.name.like('%Homeroom%')).all()
    for s in subs:
        print(f"{s.name}: {s.grade_level} {s.meetings_per_week}x {s.duration_mins}m")
