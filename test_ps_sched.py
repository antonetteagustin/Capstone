from app import app
from models import ScheduleRun, Schedule, Subject, Section

with app.app_context():
    run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    sub = Subject.query.filter_by(name='Physical Science').first()
    scheds = Schedule.query.filter_by(run_id=run.id, subject_id=sub.id).all()
    print(f"Physical Science scheduled {len(scheds)} times.")
    for s in scheds:
        print(f"Sec: {s.section.name}, Teacher: {s.teacher.name if s.teacher else 'TBA'}")
