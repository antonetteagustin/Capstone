import os
from flask import Flask
from models import db, Schedule, ScheduleRun, Section, Classroom
from sqlalchemy.orm import joinedload

app = Flask(__name__)
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'database.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db.init_app(app)

def time_to_min(t_str):
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

with app.app_context():
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    if not active_run:
        print("No active run found.")
        exit(0)
    
    schedules = Schedule.query.filter_by(run_id=active_run.id).options(
        joinedload(Schedule.section),
        joinedload(Schedule.room)
    ).all()
    
    room_schedules = {}
    for sch in schedules:
        if sch.room_id is not None:
            if sch.room_id not in room_schedules:
                room_schedules[sch.room_id] = []
            room_schedules[sch.room_id].append(sch)
            
    conflicts = []
    
    for room_id, schs in room_schedules.items():
        # group by day
        day_schs = {}
        for s in schs:
            day = s.day_of_week
            if day not in day_schs:
                day_schs[day] = []
            day_schs[day].append(s)
            
        for day, d_schs in day_schs.items():
            for i in range(len(d_schs)):
                for j in range(i + 1, len(d_schs)):
                    s1 = d_schs[i]
                    s2 = d_schs[j]
                    
                    # If they are concurrent TLE batches (same batch id, same time), it's fine
                    if s1.batch_id is not None and s2.batch_id is not None and s1.batch_id == s2.batch_id and s1.start_time == s2.start_time:
                        continue
                        
                    s1_start = time_to_min(s1.start_time)
                    s1_end = time_to_min(s1.end_time)
                    s2_start = time_to_min(s2.start_time)
                    s2_end = time_to_min(s2.end_time)
                    
                    if max(s1_start, s2_start) < min(s1_end, s2_end):
                        # True conflict
                        conflicts.append((s1, s2))

    if conflicts:
        print(f"TRUE CONFLICTS FOUND: YES ({len(conflicts)} conflicts)")
        for s1, s2 in conflicts[:20]:
            print(f"Conflict in Room {s1.room.name if s1.room else s1.room_id} on {s1.day_of_week}:")
            sec1 = s1.section.name if s1.section else f"Batch {s1.batch_id}"
            sec2 = s2.section.name if s2.section else f"Batch {s2.batch_id}"
            print(f"  - {sec1}: {s1.start_time}-{s1.end_time} ({s1.subject.name})")
            print(f"  - {sec2}: {s2.start_time}-{s2.end_time} ({s2.subject.name})")
    else:
        print("TRUE CONFLICTS FOUND: NO")
