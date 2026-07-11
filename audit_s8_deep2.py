import sys
import os

with open('scheduler.py', 'r') as f:
    code = f.read()

code = code.replace("current_failed.append({", "if False: current_failed.append({")

hook = """
        if sec_obj.name == 'S8':
            if day == 'Thursday':
                with open('s8_trace.txt', 'a') as tf:
                    tf.write(f"\\n--- S8 Thursday Depth={len(current_path) if current_path else 0} Cursor={cursor} ---\\n")
                    tf.write(f"Remaining subs: {[s.name for s in remaining_subs]}\\n")
                    for s in remaining_subs:
                        t_list = sec_teachers_map.get(s.id, [])
                        t = t_list[0] if t_list else None
                        if t:
                            busy = sorted(list(t_busy[t.id][day]))
                            if busy: tf.write(f"  {t.name} (for {s.name}): busy slots count {len(busy)}\\n")
"""
code = code.replace("def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):", "def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):\n" + hook)

with open('scheduler_patched_s8_deep.py', 'w') as f:
    f.write(code)

sys.path.insert(0, os.getcwd())
import scheduler_patched_s8_deep as scheduler

from app import app
app.app_context().push()

if os.path.exists('s8_trace.txt'):
    os.remove('s8_trace.txt')

s,d,c,r,diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)
