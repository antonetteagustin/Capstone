import os, re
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
        
        print("Starting Verification...")
        def progress(p, msg): pass
            
        try:
            _, _, _, _, diag = generate_schedule(phase='all', progress_callback=progress)
            
            # Print fifth pass recovered placements
            best = diag.get('best_solution', [])
            print("Total in best_solution:", len(best))
            
            for p in best:
                if p.get('section_id') == 26 and p.get('subject_id') == 7:
                    print(f"[EVIDENCE] sec=26, sub=7, day={p.get('day')}, teacher={p.get('teacher_id')}, name={p.get('subject_name')}")
            
            # Check mixing universally
            mixing = {}
            for p in best:
                sec = p.get('section_id')
                sub = p.get('subject_id')
                t = p.get('teacher_id')
                if sec and sub and t:
                    mixing.setdefault((sec, sub), set()).add(t)
                    
            for k, v in mixing.items():
                if len(v) > 1:
                    print(f"[MIXING CONFIRMED] sec={k[0]}, sub={k[1]} -> teachers={v}")
                    
        except Exception as e:
            print("EXCEPTION CAUGHT:", e)
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    run()
