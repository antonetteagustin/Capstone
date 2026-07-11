from app import app
from models import Subject
import json

with app.app_context():
    shs_subjects = set()
    for s in Subject.query.filter_by(department='SHS').all():
        shs_subjects.add(s.name)
    print("SHS Subjects:")
    for s in sorted(list(shs_subjects)):
        print(f"- {s}")
