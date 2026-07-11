import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Section, Subject, Teacher
import scheduler

original_solve = scheduler.solve_day_sequence

trace_log = []

def hooked_solve(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, soft_tolerances=None, best_partial=None, current_path=None, teacher_global_demand=None):
    if sec.name == 'J34':
        for sub in remaining_subs:
            if 'Values' in sub.name:
                teacher_names = [t.name for t in sub_to_teachers.get(sub.id, []) if t]
                t_name = teacher_names[0] if teacher_names else "NONE"
                trace_log.append(f"Day: {day}, Teacher: {t_name}")
                
    result = original_solve(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, soft_tolerances, best_partial, current_path, teacher_global_demand)
    
    if sec.name == 'J34' and any('Values' in sub.name for sub in remaining_subs):
        trace_log.append(f"  Result for {day} = {result}")
        
    return result

scheduler.solve_day_sequence = hooked_solve

def run_trace():
    with app.app_context():
        print("Running JHS schedule generation to track Teacher Consistency Engine for J34...")
        commits, local_failed, sec_mapping, _, diag = scheduler.generate_schedule(phase='jhs', diagnostic_mode=True, commit=False)
        
        print("\n--- TRACE LOG FOR J34 VALUES ---")
        # Deduplicate sequential prints
        last_log = None
        for log in trace_log:
            if log != last_log:
                print(log)
                last_log = log
                
        print("\n--- DIAGNOSTICS FOR J34 ---")
        for d in diag.get('details', []):
            if isinstance(d, dict) and d.get('section') == 'J34':
                print(d)

if __name__ == '__main__':
    run_trace()
