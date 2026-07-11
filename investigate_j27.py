from app import app
from models import ScheduleRun, Schedule, Section, Subject
import json

with app.app_context():
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    j27 = Section.query.filter_by(name='J27').first()
    if j27 and active_run:
        scheds = Schedule.query.filter_by(run_id=active_run.id, section_id=j27.id).all()
        print('=== Scheduled for J27 ===')
        for s in scheds:
            print(f'{s.day_of_week} {s.start_time}-{s.end_time}: {s.subject.name} by {s.teacher.name} in {s.room.name}')
            
        print('\n=== Raw Diagnostics for J27 ===')
        if active_run.conflict_log:
            try:
                log_data = json.loads(active_run.conflict_log)
                jhs_diag = log_data.get('jhs_diagnostics', [])
                for d in jhs_diag:
                    if d.get('section') == 'J27':
                        print(d)
            except Exception as e:
                print('Error parsing json:', e)
