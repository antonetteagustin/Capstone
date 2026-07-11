import os
import sys

# We will read scheduler.py and inject some debug prints into the scoring loop
with open('scheduler.py', 'r', encoding='utf-8') as f:
    code = f.read()

debug_injection = """
                            # --- DEBUG J20 ---
                            if sec.name == 'J20':
                                print(f"  Scoring {s.name} for {d}: pool_size={len(dynamic_days_pools[d])}, target={_target_caps.get(d, 99)}, dist_pen={dist_penalty}, dur_pen={dur_penalty}, score_so_far={dist_penalty + dur_penalty}")
"""

code_debug = code.replace("dur_penalty = current_day_dur / 60.0", "dur_penalty = current_day_dur / 60.0\n" + debug_injection)

# Before the loop starts, print the targets and pre-placed
pre_placed_injection = """
                if sec.name == 'J20':
                    print(f"\\n--- J20 PRE-PLACEMENT TRACE ---")
                    print(f"Target caps: {_target_caps}")
                    print("Pre-placed in dynamic_days_pools (Batch Locks):")
                    for dx in days:
                        print(f"  {dx}: {[sub.name for sub in dynamic_days_pools[dx]]}")
"""

code_debug = code_debug.replace("local_failed = []", pre_placed_injection + "\n                local_failed = []")

with open('scheduler_trace.py', 'w', encoding='utf-8') as f:
    f.write(code_debug)

from app import app
app.app_context().push()
import scheduler_trace

try:
    print("Running trace generation for J20...")
    # Just run phase='jhs' and let it hit J20
    res = scheduler_trace.generate_schedule(phase='jhs', commit=False)
except Exception as e:
    print(f"Exception: {e}")

# Now we query DB to see if any schedule is there, but since commit=False we rely on prints.
