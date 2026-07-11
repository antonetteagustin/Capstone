import sys
import os

with open('scheduler.py', 'r') as f:
    code = f.read()

# Replace OVERCAPACITY_WARNING append
code = code.replace("current_failed.append({", "if False: current_failed.append({")

hook = """
        if getattr(sec_obj, 'name', '') == 'S8':
            if day == 'Thursday':
                print(f"\\n--- S8 Thursday solve_day_sequence ---")
                print(f"Remaining subs: {[getattr(s, 'name', '') for s in remaining_subs]}")
                print(f"Cursor: {cursor}")
"""

code = code.replace("def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):", "def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):\n" + hook)

with open('scheduler_patched3.py', 'w') as f:
    f.write(code)

sys.path.insert(0, os.getcwd())
import scheduler_patched3 as scheduler

from app import app
app.app_context().push()

s,d,c,r,diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)
