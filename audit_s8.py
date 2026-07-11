import sys
import os

with open('scheduler.py', 'r') as f:
    code = f.read()

# Replace OVERCAPACITY_WARNING
code = code.replace("current_failed.append({", "if False: current_failed.append({")

# Inject print into solve_day_sequence
hook = """
        if sec_obj.name == 'S8' and day == 'Thursday':
            print(f"--- S8 Thursday solve_day_sequence ---")
            print(f"Remaining subs: {[s.name for s in remaining_subs]}")
            print(f"Total dur required: {sum(cfg['spec_dur'] if cfg['is_special'] else s.duration_mins for s in remaining_subs)}")
            print(f"cfg start: {cfg['start']}, end: {cfg['end']}")
"""
code = code.replace("def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):", "def solve_day_sequence(sec_obj, day, cursor, remaining_subs, t_busy, r_busy, cfg, sec_teachers_map, start_time_proc, current_path=None, diagnostics=None, best_partial=None, teacher_global_demand=None):\n" + hook)

# Also dump dynamic_days_pools for S8
hook2 = """
                if sec.name == 'S8':
                    print("--- S8 dynamic_days_pools ---")
                    for _d, _subs in dynamic_days_pools.items():
                        print(f"{_d}: {[s.name for s in _subs]} (Total: {sum(cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins for s in _subs)} mins)")
"""
code = code.replace("for d in days:", "for d in days:\n" + hook2, 1)

with open('scheduler_patched_s8.py', 'w') as f:
    f.write(code)

sys.path.insert(0, os.getcwd())
import scheduler_patched_s8 as scheduler

from app import app
app.app_context().push()

s,d,c,r,diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)

trace = diag.get('trace', [])
for f in trace:
    if f.get('section') == 'S8':
        print("S8 FAILURE:", f)
