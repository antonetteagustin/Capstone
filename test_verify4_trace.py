import os
os.environ['FLASK_APP'] = 'app.py'

from app import app
from scheduler_empirical4 import generate_schedule
from models import db, ScheduleRun, Schedule

def run_tests():
    with app.app_context():
        # Clear existing runs and schedules
        Schedule.query.delete()
        ScheduleRun.query.delete()
        db.session.commit()
        
        def progress(p, msg): pass
        
        try:
            print("Running instrumented schedule generator...")
            generate_schedule(phase='all', progress_callback=progress)
        except Exception as e:
            err = str(e)
            print("EXCEPTION CAUGHT:", err)
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    run_tests()
