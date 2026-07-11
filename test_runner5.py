import sys
import os

with open('scheduler.py', 'r') as f:
    code = f.read()

code = code.replace("current_failed.append({", "if False: current_failed.append({")

hook = """
        if getattr(sec, 'name', '') == 'S8':
            if day == 'Thursday':
                with open('s8_log.txt', 'a') as lf:
                    lf.write(f"\\n--- {getattr(sec, 'name', '')} {day} --- Cursor: {cursor} Depth: {len(current_path) if current_path else 0}\\n")
                    lf.write(f"Remaining subs: {[getattr(s, 'name', '') for s in remaining_subs]}\\n")
                    for s in remaining_subs:
                        t_list = sub_to_teachers.get(s.id, [])
                        t = t_list[0] if t_list else None
                        if t:
                            busy = sorted(list(t_busy[t.id][day]))
                            if busy: lf.write(f"  {t.name} (for {s.name}): busy count {len(busy)} {busy[:5]}...\\n")
"""

orig_sig = "def solve_day_sequence(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, soft_tolerances=None, best_partial=None, current_path=None, teacher_global_demand=None):"
new_sig = orig_sig + "\n" + hook
code = code.replace(orig_sig, new_sig)

with open('scheduler_patched5.py', 'w') as f:
    f.write(code)

sys.path.insert(0, os.getcwd())
import scheduler_patched5 as scheduler

from app import app
app.app_context().push()

if os.path.exists('s8_log.txt'):
    os.remove('s8_log.txt')

s,d,c,r,diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)
print("Finished generation.")
