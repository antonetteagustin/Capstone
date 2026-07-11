from app import app
from scheduler import generate_schedule
from models import db, ScheduleRun, Schedule

def run():
    with app.app_context():
        # Clear existing runs and schedules
        Schedule.query.delete()
        ScheduleRun.query.delete()
        db.session.commit()
        
        print("Starting Generation...")
        def progress(p, msg):
            print(f"[{p}%] {msg}")
            
        generate_schedule(phase='all', progress_callback=progress)
        
        # Check results
        run = ScheduleRun.query.first()
        if run:
            print(f"\nGeneration Finished. Active: {run.is_active}")
            print(f"Conflicts: {run.conflicts}")
            print(f"Conflict Log:\n{run.conflict_log[:500]}...")
        else:
            print("No run created.")

if __name__ == "__main__":
    run()
