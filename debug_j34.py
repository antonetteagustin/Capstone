from app import app
from scheduler import generate_schedule
from models import ScheduleRun, Schedule, Section, Subject
import sys
ctx=app.app_context()
ctx.push()
ScheduleRun.query.delete()
Schedule.query.delete()
res, dur, failed, status, diag = generate_schedule(phase='all', commit=True)
j34=Section.query.filter_by(name='J34').first()
scheds=Schedule.query.filter_by(section_id=j34.id, day_of_week='Friday').all()
print('J34 FRIDAY SCHEDULES:')
for s in scheds:
    print(s.subject.name, s.start_time, s.end_time)
