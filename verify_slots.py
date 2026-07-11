import os
from app import app, db
from models import Section, Schedule, Subject, Setting, ScheduleRun
from scheduler import get_section_day_config, get_section_shift, time_to_min

app.app_context().push()

# Find an AM section
target_sec = None
for sec in Section.query.all():
    shift = get_section_shift(sec.department, sec.grade_level)
    if shift == 'AM':
        target_sec = sec
        break

if not target_sec:
    print("No AM section found.")
    exit()

days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
daily_cap = {}
weekly_cap = 0
special_mode_slots = 0
pinned_slots = 0

for day in days:
    cfg = get_section_day_config(target_sec, day)
    # calculate total minutes available
    start = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
    end = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
    day_mins = end - start
    
    # subtract breaks
    for b in cfg['breaks']:
        b_s = time_to_min(b[0]) if isinstance(b[0], str) else b[0]
        b_e = time_to_min(b[1]) if isinstance(b[1], str) else b[1]
        day_mins -= (b_e - b_s)
    
    slots = int(day_mins / 50) # assuming 50 min per subject as per prompt
    if cfg.get('is_special', False) or cfg.get('special_mode', False):
        special_mode_slots += slots
    daily_cap[day] = slots
    weekly_cap += slots

print(f"Section: {target_sec.name} ({target_sec.department} Grade {target_sec.grade_level})")
print(f"Shift: AM")
print(f"Weekly Capacity: {weekly_cap}")
print(f"Daily Capacity: {daily_cap}")
print(f"Special Mode Slots: {special_mode_slots}")

reqs = Subject.query.filter_by(grade_level=target_sec.grade_level, department=target_sec.department).all()

req_meetings = {}
for sub in reqs:
    meetings = getattr(sub, 'meetings_per_week', 0)
    req_meetings[sub.name] = meetings
    if getattr(sub, 'pinned_day', None):
        pinned_slots += meetings

print(f"Pinned Slots: {pinned_slots}")

print("\nRequired meetings:")
for k, v in req_meetings.items():
    print(f"{k} = {v}")

active_r = ScheduleRun.query.filter_by(is_active=True).first()
if active_r:
    scheds = Schedule.query.filter_by(run_id=active_r.id, section_id=target_sec.id).all()
else:
    scheds = Schedule.query.filter_by(section_id=target_sec.id).all()

dist = {d: 0 for d in days}
for s in scheds:
    if s.day in dist:
        dist[s.day] += 1

print("\nRemaining available slots:")
remaining = {d: daily_cap[d] - dist[d] for d in days}
for d in days:
    print(f"{d} = {remaining[d]}")

print("\nGenerated distribution:")
for d in days:
    print(f"{d} = {dist[d]}")
