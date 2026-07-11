import os
from app import app
from models import Section, Subject

app.app_context().push()

sec = Section.query.filter_by(name='J20').first()
reqs = sec.requirements if hasattr(sec, 'requirements') else []
if not reqs:
    reqs = Subject.query.filter_by(grade_level=sec.grade_level, department=sec.department).all()

print(f"Section {sec.name} subjects:")
for r in reqs:
    sub = r.subject if hasattr(r, 'subject') else r
    pinned = getattr(sub, 'pinned_day', None)
    print(f"  {sub.name}: {sub.meetings_per_week} meetings, Pinned: {pinned}")
