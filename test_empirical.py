import os
os.environ['FLASK_APP'] = 'app.py'

from app import app
from scheduler_empirical import generate_schedule
from models import db, ScheduleRun, Schedule

def run():
    with app.app_context():
        # Clear existing runs and schedules
        Schedule.query.delete()
        ScheduleRun.query.delete()
        db.session.commit()
        
        print("Starting Empirical Generation...")
        def progress(p, msg):
            pass # suppress normal progress logs
            
        try:
            generate_schedule(phase='all', progress_callback=progress)
        except Exception as e:
            print("EXCEPTION CAUGHT:", e)
            
        # Check results
        run = ScheduleRun.query.first()
        if run:
            print(f"\nGeneration Finished. Status: {run.status}")
        else:
            print("No run created.")
            
        # Print final schedule
        schedules = Schedule.query.all()
        print(f"Total schedules created: {len(schedules)}")
        
        # Verify teacher mixing (Obj 2 & 4)
        mixing = {}
        for s in schedules:
            if s.section_id and s.subject_id:
                key = (s.section_id, s.subject_id)
                mixing.setdefault(key, set()).add(s.teacher_id)
                
        for k, v in mixing.items():
            if len(v) > 1:
                print(f"[MIXING FOUND] sec={k[0]}, sub={k[1]} -> teachers={v}")

if __name__ == "__main__":
    run()
