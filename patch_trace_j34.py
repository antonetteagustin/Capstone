import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

trace_logic = """        def _live_domain_size(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            viable = 0
            
            is_j34_ap = (sec.name == 'J34' and day == 'Friday' and s.name == 'Araling Panlipunan')
            if is_j34_ap:
                print(f"\\n--- J34 AP Domain Eval ---")
                print(f"Duration required: {s_dur}")
                print(f"Shift: {cfg['start']} to {cfg['end']}")
                print(f"Breaks: {cfg['breaks']}")
                print(f"Sec Busy: {sec_busy}")
                
            for t in sub_to_teachers.get(s.id, []):
                if t is None: continue
                used_mins = len(t_busy[t.id][day]) * 5
                load_grace = soft_tolerances.get('load_grace_mins', 0) if soft_tolerances else 0
                
                if is_j34_ap:
                    print(f"  Teacher {t.name} (ID {t.id}): used_mins={used_mins}, max={t.max_hours_per_day}, grace={load_grace}")
                    print(f"  Teacher busy slots: {t_busy[t.id][day]}")
                    
                if used_mins + s_dur > t.max_hours_per_day + load_grace:
                    if is_j34_ap: print("    -> Pruned by max_hours")
                    continue
                    
                slot_found = False
                for scan in range(cfg['start'], cfg['end'] - s_dur + 5, 5):
                    candidate = set(range(scan, scan + s_dur, 5))
                    overlaps_break = any(not (scan + s_dur <= b_s or scan >= b_e) for b_s, b_e in cfg['breaks'])
                    if overlaps_break or not candidate.isdisjoint(sec_busy):
                        continue
                    if candidate.isdisjoint(t_busy[t.id][day]):
                        viable += 1
                        slot_found = True
                        break
                
                if is_j34_ap:
                    if slot_found:
                        print("    -> Viable slot found!")
                    else:
                        print("    -> Pruned by discrete slot scan (no valid slots available)")
            
            if is_j34_ap:
                print(f"Total viable: {viable}")
            return viable"""

old_logic = """        def _live_domain_size(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            viable = 0
            for t in sub_to_teachers.get(s.id, []):
                if t is None: continue
                used_mins = len(t_busy[t.id][day]) * 5
                load_grace = soft_tolerances.get('load_grace_mins', 0) if soft_tolerances else 0
                if used_mins + s_dur > t.max_hours_per_day + load_grace: continue
                for scan in range(cfg['start'], cfg['end'] - s_dur + 5, 5):
                    candidate = set(range(scan, scan + s_dur, 5))
                    overlaps_break = any(not (scan + s_dur <= b_s or scan >= b_e) for b_s, b_e in cfg['breaks'])
                    if overlaps_break or not candidate.isdisjoint(sec_busy): continue
                    if candidate.isdisjoint(t_busy[t.id][day]):
                        viable += 1
                        break
            return viable"""

code = code.replace(old_logic, trace_logic)

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Injected J34 trace logic.")
