import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Subject

with app.app_context():
    subs = Subject.query.filter_by(department='JHS').all()
    for s in subs:
        print(f"Sub: {s.name}, Grade: {s.grade_level}, Dur: {s.duration_mins}, Meet: {s.meetings_per_week}")
