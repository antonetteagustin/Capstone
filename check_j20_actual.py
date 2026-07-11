import os
from app import app
from scheduler import generate_schedule
from models import Section, Schedule, ScheduleRun

app.app_context().push()

# Run actual generation
res = generate_schedule(phase='jhs', commit=True)
print(f"Generated: {res[0]}")

days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
def check_distribution(label, sec):
    if not sec: return
    active_r = ScheduleRun.query.filter_by(is_active=True).first()
    scheds = Schedule.query.filter_by(run_id=active_r.id, section_id=sec.id).all() if active_r else Schedule.query.filter_by(section_id=sec.id).all()
    dist = {d: 0 for d in days}
    for s in scheds:
        if s.subject.name not in ['BREAK', 'HOMEROOM']:
            dist[s.day_of_week] += 1
            
    print(f"\n{label} ({sec.name}):")
    for d in days:
        print(f"{d[:3]}: {dist[d]}")

check_distribution('Grade 9', Section.query.filter_by(name='J20').first())
