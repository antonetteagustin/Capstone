import sys
import os

with open('scheduler.py', 'r') as f:
    code = f.read()

# Replace OVERCAPACITY_WARNING append
code = code.replace("current_failed.append({", "if False: current_failed.append({")

hook = """
        if sec_obj.name == 'S8' and day == 'Thursday':
            print(f"\\n--- S8 Thursday solve_day_sequence (Depth={len(current_path) if current_path else 0}) ---")
            print(f"Remaining subs: {[s.name for s in remaining_subs]}")
            print(f"Cursor: {cursor}")
            for s in remaining_subs:
                t_list = sec_teachers_map.get(s.id, [])
                t = t_list[0] if t_list else None
                if t:
                    busy = sorted(list(t_busy[t.id][day]))
                    if busy: print(f"  {t.name} (for {s.name}): busy count {len(busy)}")
"""

code = code.replace("def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):", "def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):\n" + hook)

with open('scheduler_patched2.py', 'w') as f:
    f.write(code)

sys.path.insert(0, os.getcwd())
import scheduler_patched2 as scheduler

from app import app
app.app_context().push()

s,d,c,r,diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)

trace = diag.get('trace', [])
print("First Real Failure:")
print(trace[0] if trace else "None")
