import os
import sys

with open('scheduler.py', 'r', encoding='utf-8') as f:
    code = f.read()

code_clean = code.replace("""                            else:
                                # Bonus to strongly front-load subjects to early days to guarantee they fill first
                                _d_idx = days.index(d) if d in days else 0
                                dist_penalty -= (5 - _d_idx) * 500""", "")

prop_injection = """
                            # --- LOCALE TARGET CAPACITY PENALTY ---
                            _cap = _target_caps.get(d, 99)
                            if len(dynamic_days_pools[d]) >= _cap:
                                dist_penalty += 20000  # Strong soft penalty to push excess slots to later days
                            else:
                                # Proportional Fill Penalty: keeps days balanced relative to their target caps
                                _fill_ratio = len(dynamic_days_pools[d]) / max(1, _cap)
                                dist_penalty += _fill_ratio * 5000
                            # --------------------------------------
"""

code_prop = code_clean.replace("""                            # --- LOCALE TARGET CAPACITY PENALTY ---
                            if len(dynamic_days_pools[d]) >= _target_caps.get(d, 99):
                                dist_penalty += 20000  # Strong soft penalty to push excess slots to later days
                            # --------------------------------------""", prop_injection)

with open('scheduler_prop.py', 'w', encoding='utf-8') as f:
    f.write(code_prop)

print("Created simulation file. Now running tests...")

from app import app, db
from models import Section, Schedule, ScheduleRun

app.app_context().push()

import scheduler_prop
print("\\n--- Running Proposed Proportional Penalty Simulation ---")
try:
    res = scheduler_prop.generate_schedule(phase='all', commit=True)
    print(f"Complete: {res[0]}, Failures: {res[2]}, Status: {res[3]}")
except Exception as e:
    print(f"Exception: {e}")
    sys.exit(1)

days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
def check_distribution(label, sec):
    if not sec: return
    active_r = ScheduleRun.query.filter_by(is_active=True).first()
    scheds = Schedule.query.filter_by(run_id=active_r.id, section_id=sec.id).all() if active_r else Schedule.query.filter_by(section_id=sec.id).all()
    dist = {d: 0 for d in days}
    for s in scheds:
        if s.subject.name not in ['BREAK', 'HOMEROOM']:
            dist[s.day_of_week] += 1
            
    print(f"\n{label} ({sec.name}):")
    for d in days:
        print(f"{d[:3]}: {dist[d]}")

check_distribution('JHS AM', Section.query.filter_by(department='JHS', grade_level=8).first())
check_distribution('JHS PM', Section.query.filter_by(department='JHS', grade_level=7).first())
check_distribution('SHS', Section.query.filter_by(department='SHS').first())
check_distribution('Grade 9', Section.query.filter_by(grade_level=9).first())
