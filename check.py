from app import app, db
from models import Section

with app.app_context():
    all_secs = Section.query.all()
    for s in all_secs:
        print(f"ID={s.id} Name='{s.name}' Dept='{s.department}' GL='{s.grade_level}'")
