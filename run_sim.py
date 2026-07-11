import os
import sys

with open('scheduler.py', 'r', encoding='utf-8') as f:
    code = f.read()

calc_injection = """
                dynamic_days_pools = {d: [] for d in days}
                sorted_subs = sorted(list(sec_subs), key=lambda s: -(s.duration_mins * s.meetings_per_week))
                
                # --- CEIL TARGET CALCULATION ---
                import math
                _rem = 0
                for _s in sorted_subs:
                    _b_id = getattr(_s, 'locked_batch_id', None)
                    if not (_b_id and _b_id in batch_time_locks):
                        _rem += getattr(_s, 'meetings_per_week', 0)
                
                _target_caps = {}
                for i, _d in enumerate(days):
                    _rem_days = 5 - i
                    _cap = math.ceil(_rem / _rem_days) if _rem_days > 0 else _rem
                    _target_caps[_d] = _cap
                    _rem -= _cap
                # -------------------------------
"""

hard_injection = """
                            dist_penalty = dynamic_days_pools[d].count(s) * 1000
                            if len(dynamic_days_pools[d]) >= _target_caps[d]:
                                dist_penalty += 100000000  # Blocking
"""

soft_injection = """
                            dist_penalty = dynamic_days_pools[d].count(s) * 1000
                            if len(dynamic_days_pools[d]) >= _target_caps[d]:
                                dist_penalty += 20000  # Soft
"""

code_base = code.replace(
    "                dynamic_days_pools = {d: [] for d in days}\n                sorted_subs = sorted(list(sec_subs), key=lambda s: -(s.duration_mins * s.meetings_per_week))",
    calc_injection
)

code_hard = code_base.replace(
    "                            dist_penalty = dynamic_days_pools[d].count(s) * 1000",
    hard_injection
)
code_soft = code_base.replace(
    "                            dist_penalty = dynamic_days_pools[d].count(s) * 1000",
    soft_injection
)

with open('scheduler_hard.py', 'w', encoding='utf-8') as f:
    f.write(code_hard)

with open('scheduler_soft.py', 'w', encoding='utf-8') as f:
    f.write(code_soft)

print("Created simulation files. Now running tests...")

import time
from app import app

app.app_context().push()

import scheduler_hard
print("\\n--- Running HARD Limit Simulation (All) ---")
try:
    res = scheduler_hard.generate_schedule(phase='jhs', commit=False)
    print(f"Complete: {res[0]}, Failures: {res[2]}, Status: {res[3]}")
except Exception as e:
    print(f"Hard Limit Exception: {e}")

import scheduler_soft
print("\\n--- Running SOFT Limit Simulation (All) ---")
try:
    res = scheduler_soft.generate_schedule(phase='jhs', commit=False)
    print(f"Complete: {res[0]}, Failures: {res[2]}, Status: {res[3]}")
except Exception as e:
    print(f"Soft Limit Exception: {e}")
