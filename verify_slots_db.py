import os
from app import app
from models import Section, Schedule, Subject, Setting, ScheduleRun, db
from datetime import datetime

def time_to_min(t_str):
    if not isinstance(t_str, str): return t_str
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

app.app_context().push()

settings = {s.key: s.value for s in Setting.query.all()}

active_r = ScheduleRun.query.filter_by(is_active=True).first()
if active_r:
    sched = Schedule.query.filter_by(run_id=active_r.id).first()
else:
    sched = Schedule.query.first()

if not sched:
    print("No schedules found.")
    exit()
    
target_sec = sched.section
if not target_sec:
    target_sec = Section.query.first()

days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
daily_cap = {}
weekly_cap = 0
special_mode_slots = 0
pinned_slots = 0

shift = 'AM' if 'AM' in target_sec.name.upper() else 'AM' # simplified
print(f"Section: {target_sec.name} ({target_sec.department} Grade {target_sec.grade_level})")
print(f"Shift: {shift}")

for day in days:
    is_special = (settings.get('special_mode_day') == day)
    start_str = settings.get('jhs_special_am_start' if is_special else 'jhs_am_start', '05:45')
    end_str = settings.get('jhs_special_am_end' if is_special else 'jhs_am_end', '11:50')
    
    start_min = time_to_min(start_str)
    end_min = time_to_min(end_str)
    day_mins = end_min - start_min
    
    # breaks 15 mins
    day_mins -= 15
    
    slots = int(day_mins / 50)
    if is_special:
        special_mode_slots += slots
    daily_cap[day] = slots
    weekly_cap += slots

print(f"Weekly Capacity: {weekly_cap}")
print(f"Daily Capacity: {daily_cap}")
print(f"Special Mode Slots: {special_mode_slots}")

reqs = target_sec.requirements if hasattr(target_sec, 'requirements') else []
if not reqs:
    reqs = Subject.query.filter_by(grade_level=target_sec.grade_level, department=target_sec.department).all()

req_meetings = {}
for r in reqs:
    sub = r.subject if hasattr(r, 'subject') else r
    meetings = getattr(sub, 'meetings_per_week', getattr(r, 'meetings_per_week', 0))
    req_meetings[sub.name] = meetings
    if getattr(sub, 'pinned_day', None):
        pinned_slots += meetings

print(f"Pinned Slots: {pinned_slots}")
print("\nRequired meetings:")
for k, v in req_meetings.items():
    print(f"{k} = {v}")

if active_r:
    scheds = Schedule.query.filter_by(run_id=active_r.id, section_id=target_sec.id).all()
else:
    scheds = Schedule.query.filter_by(section_id=target_sec.id).all()

dist = {d: 0 for d in days}
for s in scheds:
    if s.day_of_week in dist and s.subject.name not in ['BREAK', 'HOMEROOM']:
        dist[s.day_of_week] += 1

print("\nRemaining available slots:")
remaining = {d: daily_cap[d] - dist[d] for d in days}
for d in days:
    print(f"{d} = {remaining[d]}")

print("\nGenerated distribution:")
for d in days:
    print(f"{d} = {dist[d]}")
