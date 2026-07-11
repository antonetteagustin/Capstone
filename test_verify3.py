import os
os.environ['FLASK_APP'] = 'app.py'

from app import app
from scheduler_empirical3 import generate_schedule
from models import db, ScheduleRun, Schedule

def run():
    with app.app_context():
        # Clear existing runs and schedules
        Schedule.query.delete()
        ScheduleRun.query.delete()
        db.session.commit()
        
        print("Starting Final Verification...")
        def progress(p, msg): pass
            
        try:
            _, _, _, _, diag = generate_schedule(phase='all', progress_callback=progress)
            
            best = diag.get('best_solution', [])
            fifth = diag.get('fifth_pass_placements', [])
            
            # Combine them as the Fifth Pass appends its stuff
            all_placements = best
            
            # Check mixing universally
            mixing = {}
            for p in all_placements:
                sec = p.get('section_id')
                sub = p.get('subject_id')
                t = p.get('teacher_id')
                pass_name = p.get('pass_name', 'Unknown')
                if sec and sub and t:
                    mixing.setdefault((sec, sub), {}).setdefault(t, set()).add(pass_name)
                    
            violations = 0
            for (sec, sub), t_dict in mixing.items():
                if len(t_dict) > 1:
                    violations += 1
                    print(f"Violation: sec={sec}, sub={sub}, teacher_ids={list(t_dict.keys())}")
                    for t, passes in t_dict.items():
                        print(f"    Originating passes: {passes}")
            
            print(f"\\nTeacher mixing detected:\\n{violations}")
            
            # Report counts
            fifth_count = sum(1 for p in all_placements if 'Fifth Pass' in str(p.get('pass_name', '')))
            print(f"Fifth Pass placements: {fifth_count}")
            
            # Unresolvable check
            unres = diag.get('unresolvable', [])
            if unres:
                print(f"Unmet meetings left: {len(unres)}")
                print(f"System reported incomplete/infeasible gracefully.")
            
        except Exception as e:
            print("EXCEPTION CAUGHT:", e)

if __name__ == "__main__":
    run()
