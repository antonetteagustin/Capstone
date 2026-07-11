import os
os.environ['FLASK_APP'] = 'app.py'

from app import app
from scheduler_empirical2 import generate_schedule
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
            
            best = diag.get('best_solution', [])
            
            # Check mixing universally
            mixing = {}
            for p in best:
                sec = p.get('section_id')
                sub = p.get('subject_id')
                t = p.get('teacher_id')
                pass_name = p.get('pass_name', 'Unknown')
                if sec and sub and t:
                    mixing.setdefault((sec, sub), {}).setdefault(t, set()).add(pass_name)
                    
            for (sec, sub), t_dict in mixing.items():
                if len(t_dict) > 1:
                    print(f"[MIXING CONFIRMED] sec={sec}, sub={sub}")
                    for t, passes in t_dict.items():
                        print(f"    Teacher {t} placed by: {passes}")
                    
        except Exception as e:
            print("EXCEPTION CAUGHT:", e)
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    run()
