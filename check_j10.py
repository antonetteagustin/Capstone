from app import app
from models import ScheduleRun, Schedule, Section

with app.app_context():
    r = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    j10 = Section.query.filter_by(name='J10').first()
    if j10:
        scheds = Schedule.query.filter_by(run_id=r.id, section_id=j10.id).all()
        print(f"J10 schedules count: {len(scheds)}")
        for s in scheds:
            print(f'{s.day_of_week} {s.start_time}-{s.end_time}: {s.subject.name} by {s.teacher.name} in {s.room.name}')
