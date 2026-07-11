from app import app
from scheduler import generate_schedule
from models import ScheduleRun, Schedule, Section, Subject
import sys
ctx=app.app_context()
ctx.push()
ScheduleRun.query.delete()
Schedule.query.delete()
res, dur, failed, status, diag = generate_schedule(phase='all', commit=True)
for name in ['J35', 'J26']:
    sec=Section.query.filter_by(name=name).first()
    scheds=Schedule.query.filter_by(section_id=sec.id, day_of_week='Friday').all()
    print(f'{name} FRIDAY SCHEDULES:')
    for s in scheds:
        print(s.subject.name, s.start_time, s.end_time)
