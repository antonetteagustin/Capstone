from app import app
from models import ScheduleRun, Schedule, Section

with app.app_context():
    r = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    print("Latest run ID:", r.id, "Active:", r.is_active, "Date:", r.created_at)
    j27 = Section.query.filter_by(name='J27').first()
    if j27:
        scheds = Schedule.query.filter_by(run_id=r.id, section_id=j27.id).all()
        print(f"J27 schedules count: {len(scheds)}")
        for s in scheds:
            print(f'{s.day_of_week} {s.start_time}-{s.end_time}: {s.subject.name} by {s.teacher.name} in {s.room.name}')
