import os
os.environ['FLASK_APP'] = 'app.py'

from app import app
from scheduler import generate_schedule
from models import db, ScheduleRun, Schedule
import sys

def run_tests():
    with app.app_context():
        results = []
        for i in range(1, 6):
            # Clear existing runs and schedules
            Schedule.query.delete()
            ScheduleRun.query.delete()
            db.session.commit()
            
            def progress(p, msg): pass
            
            run_data = {
                'run': i,
                'status': 'UNKNOWN',
                'mixing': 0,
                'fifth': 0,
                'unresolved': 0,
                'duplicates': 0,
                'multiple_teacher': 0
            }
            
            try:
                complete, dur, fails, status_label, diag = generate_schedule(phase='all', progress_callback=progress)
                run_data['status'] = status_label.upper()
                
                best = diag.get('best_solution', [])
                
                # Mixing manually (just to double check)
                mixing = {}
                for p in best:
                    sec = p.get('section_id')
                    sub = p.get('subject_id')
                    t = p.get('teacher_id')
                    if sec and sub and t:
                        mixing.setdefault((sec, sub), set()).add(t)
                        
                run_data['mixing'] = sum(1 for ts in mixing.values() if len(ts) > 1)
                run_data['fifth'] = diag.get('fifth_pass_recovered', 0)
                run_data['unresolved'] = diag.get('unresolvable_count', 0)
                
            except Exception as e:
                err = str(e)
                run_data['status'] = 'FAILED'
                if "Same-day duplicate" in err:
                    run_data['duplicates'] += 1
                if "Multiple teachers" in err:
                    run_data['multiple_teacher'] += 1
                    
                run_data['mixing'] = 'N/A'
                run_data['fifth'] = 'N/A'
                run_data['unresolved'] = 'N/A'
                    
            results.append(run_data)

        print("\\n\\n================ FINAL SUMMARY ================\\n")
        print("| Run | Status | Teacher Mixing | Duplicates | Fifth Pass Placements | Unresolved | Multiple Teacher |")
        print("| --- | ------ | -------------- | ---------- | --------------------- | ---------- | ---------------- |")
        for r in results:
            print(f"| {r['run']:<3} | {r['status']:<6} | {str(r['mixing']):<14} | {str(r['duplicates']):<10} | {str(r['fifth']):<21} | {str(r['unresolved']):<10} | {str(r['multiple_teacher']):<16} |")

if __name__ == "__main__":
    run_tests()
