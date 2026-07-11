import os
os.environ['FLASK_APP'] = 'app.py'

from app import app
from scheduler_empirical4 import generate_schedule
from models import db, ScheduleRun, Schedule

def run_tests():
    with app.app_context():
        for i in range(1, 6):
            Schedule.query.delete()
            ScheduleRun.query.delete()
            db.session.commit()
            
            def progress(p, msg): pass
            
            try:
                print(f"\\n--- Running iteration {i} ---")
                generate_schedule(phase='all', progress_callback=progress)
                print(f"Iteration {i} completed without mixing violation.")
            except Exception as e:
                err = str(e)
                print(f"EXCEPTION CAUGHT in iteration {i}: {err}")

if __name__ == "__main__":
    run_tests()
