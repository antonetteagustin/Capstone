import os
import sys
from app import app
from models import Section, Schedule, ScheduleRun

def check_distribution(label, sec):
    if not sec: return
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    active_r = ScheduleRun.query.filter_by(is_active=True).first()
    scheds = Schedule.query.filter_by(run_id=active_r.id, section_id=sec.id).all() if active_r else Schedule.query.filter_by(section_id=sec.id).all()
    dist = {d: 0 for d in days}
    for s in scheds:
        if s.subject.name not in ['BREAK', 'HOMEROOM']:
            dist[s.day_of_week] += 1
    
    out = f"  {label} ({sec.name}): "
    out += ", ".join(f"{d[:3]}: {dist[d]}" for d in days)
    print(out)
    return [dist[d] for d in days]

def patch_and_run(variant_code, label):
    with open('scheduler.py', 'r', encoding='utf-8') as f:
        code = f.read()

    current_block = """                            # --- LOCALE TARGET CAPACITY PENALTY ---
                            _cap = _target_caps.get(d, 99)
                            if len(dynamic_days_pools[d]) >= _cap:
                                dist_penalty += 20000  # Strong soft penalty to push excess slots to later days
                            else:
                                _fill_ratio = len(dynamic_days_pools[d]) / max(1, _cap)
                                dist_penalty += _fill_ratio * 5000
                            # --------------------------------------"""

    new_block = f"""                            # --- LOCALE TARGET CAPACITY PENALTY ---
                            _cap = _target_caps.get(d, 99)
                            if len(dynamic_days_pools[d]) >= _cap:
                                dist_penalty += 20000
                            else:
                                _fill_ratio = len(dynamic_days_pools[d]) / max(1, _cap)
                                _d_idx = days.index(d) if d in days else 0
{variant_code}
                            # --------------------------------------"""

    if current_block not in code:
        # Fallback in case it's already patched
        import re
        code = re.sub(r'# --- LOCALE TARGET CAPACITY PENALTY ---.*?# --------------------------------------', new_block, code, flags=re.DOTALL)
    else:
        code = code.replace(current_block, new_block)
    
    with open('scheduler_tune2.py', 'w', encoding='utf-8') as f:
        f.write(code)

    print(f"\\nTesting: {label}")
    
    import importlib
    if 'scheduler_tune2' in sys.modules:
        del sys.modules['scheduler_tune2']
    import scheduler_tune2

    try:
        app.app_context().push()
        res = scheduler_tune2.generate_schedule(phase='all', commit=True)
        print(f"Status: {res[0]}, Dropped: {res[2]}")
        d1 = check_distribution('JHS AM', Section.query.filter_by(department='JHS', grade_level=8).first())
        d2 = check_distribution('SHS', Section.query.filter_by(department='SHS').first())
        d3 = check_distribution('Grade 9', Section.query.filter_by(grade_level=9).first())
        if d1 == [7,7,7,6,6] and d3 == [6,6,6,5,5]:
            print("  *** PERFECT MATCH FOUND ***")
    except Exception as e:
        print(f"Exception: {e}")

app.app_context().push()

for weight in [200, 300, 400, 500, 600, 800]:
    patch_and_run(
        f"                                dist_penalty += _fill_ratio * 5000 + _d_idx * {weight}",
        f"Proportional + Linear Penalty (+{weight} per day)"
    )
