import os
from app import app, db
from scheduler import generate_schedule
from models import Section, Schedule, ScheduleRun

app.app_context().push()

print("Running full regression (phase='all')...")
try:
    complete, dur, failures, status, diag = generate_schedule(phase='all', commit=True)
    print(f"Generated successfully: {complete}")
    print(f"Dropped subjects count: {failures}")
    print(f"Status: {status}")
except Exception as e:
    print(f"Error during generation: {e}")
    exit(1)

# Check weekly distribution shape
days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']

def check_distribution(dept, grade_level, label):
    # Find active run
    active_r = ScheduleRun.query.filter_by(is_active=True).first()
    
    sec = Section.query.filter_by(department=dept, grade_level=grade_level).first()
    if not sec:
        print(f"No section found for {label}")
        return
        
    scheds = Schedule.query.filter_by(run_id=active_r.id, section_id=sec.id).all() if active_r else Schedule.query.filter_by(section_id=sec.id).all()
    
    dist = {d: 0 for d in days}
    for s in scheds:
        # Ignore structural subjects that might be pinned/fixed
        if s.subject.name not in ['BREAK', 'HOMEROOM']:
            dist[s.day_of_week] = dist.get(s.day_of_week, 0) + 1
            
    print(f"\nWeekly Distribution for {label} (Section: {sec.name}):")
    for d in days:
        print(f"{d[:3]}: {dist[d]}")

check_distribution('JHS', 8, 'JHS AM')
check_distribution('JHS', 7, 'JHS PM')
check_distribution('SHS', 11, 'SHS')
