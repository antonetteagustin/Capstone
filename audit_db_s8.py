from app import app
from models import Section, Subject, Teacher, db
import json

app.app_context().push()

s8 = Section.query.filter_by(name='S8').first()
print("S8 Subjects:")
sec_subs = s8.subjects
sub_names = [s.name for s in sec_subs]

teachers = Teacher.query.filter_by(department='SHS').all()
sec_teachers_map = {}

def gl_match(sec_gl, t_gls):
    if not t_gls: return False
    return str(sec_gl) in [g.strip() for g in t_gls.split(',')]

for sub in sec_subs:
    eligible = []
    for t in teachers:
        if gl_match(s8.grade_level, t.grade_levels):
            # check if teacher teaches this subject
            if any(ts.id == sub.id for ts in t.subjects):
                eligible.append(t.name)
    sec_teachers_map[sub.name] = eligible
    print(f"- {sub.name}: {eligible}")

print("\nWorkload Distribution Analysis:")
total_duration = sum(s.duration_mins * s.meetings_per_week for s in sec_subs)
print(f"Total required duration (uncompressed): {total_duration}")

for sub in sec_subs:
    print(f"  {sub.name}: {sub.duration_mins}m x {sub.meetings_per_week}")
