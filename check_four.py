from app import app
from models import ScheduleRun, Schedule, Section

with app.app_context():
    r = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    scheds = Schedule.query.filter_by(run_id=r.id, teacher_id=4).all()
    print(f"Teacher Four schedules count: {len(scheds)}")
    for s in scheds:
        section_name = Section.query.get(s.section_id).name if s.section_id else 'None'
        print(f'{s.day_of_week} {s.start_time}-{s.end_time}: {s.subject.name} for {section_name} in {s.room.name}')
