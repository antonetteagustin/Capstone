import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

old_domain_size = """        def _live_domain_size(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            viable = 0
            for t in sub_to_teachers.get(s.id, []):
                if t is None: continue
                used_mins = len(t_busy[t.id][day]) * 5
                if used_mins + s_dur > t.max_hours_per_day: continue
                for scan in range(cfg['start'], cfg['end'] - s_dur + 5, 5):"""

new_domain_size = """        def _live_domain_size(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            viable = 0
            for t in sub_to_teachers.get(s.id, []):
                if t is None: continue
                used_mins = len(t_busy[t.id][day]) * 5
                load_grace = soft_tolerances.get('load_grace_mins', 0) if soft_tolerances else 0
                if used_mins + s_dur > t.max_hours_per_day + load_grace: continue
                for scan in range(cfg['start'], cfg['end'] - s_dur + 5, 5):"""

code = code.replace(old_domain_size, new_domain_size)

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Fixed soft_tolerances in lookahead")
