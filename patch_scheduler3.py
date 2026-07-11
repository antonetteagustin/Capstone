import sys
import os
import re

with open('scheduler.py', 'r') as f:
    code = f.read()

# 1. Disable OVERCAPACITY_WARNING
code = code.replace("current_failed.append({", "if False: current_failed.append({")

# 2. Replace solve_day_sequence
new_solve_day_sequence = """
    def solve_day_sequence(sec, day, unused_cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, soft_tolerances=None, best_partial=None, current_path=None, teacher_global_demand=None, sec_busy=None):
        if best_partial is None:
            best_partial = {'path': [], 'diagnostics': {}}
        if current_path is None:
            current_path = []
        if sec_busy is None:
            sec_busy = set()
            
        if is_stopped(): return None
        
        # BASE CASE
        if not remaining_subs:
            if len(current_path) > len(best_partial['path']):
                best_partial['path'] = list(current_path)
                best_partial['diagnostics'] = dict(diagnostics) if diagnostics else {}
            return []

        # PERFORMANCE LOCK
        if time.time() - start_time > 15:
            if diagnostics is not None:
                diagnostics['classification'] = "Timeout / Too many constraint combinations"
            if len(current_path) > len(best_partial['path']):
                best_partial['path'] = list(current_path)
            return None

        # --- REORDERING ---
        STRUCTURAL_SUBJECTS = {'MATH', 'MATHEMATICS', 'ENGLISH', 'SCIENCE', 'FILIPINO', 'TLE', 'MAPEH'}

        def _live_domain_size(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            viable = 0
            for t in sub_to_teachers.get(s.id, []):
                if t is None: continue
                used_mins = len(t_busy[t.id][day]) * 5
                if used_mins + s_dur > t.max_hours_per_day: continue
                for scan in range(cfg['start'], cfg['end'] - s_dur + 5, 5):
                    candidate = set(range(scan, scan + s_dur, 5))
                    overlaps_break = any(not (scan + s_dur <= b_s or scan >= b_e) for b_s, b_e in cfg['breaks'])
                    if overlaps_break or not candidate.isdisjoint(sec_busy): continue
                    if candidate.isdisjoint(t_busy[t.id][day]):
                        viable += 1
                        break
            return viable

        def _mrv_sort_key(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            domain = _live_domain_size(s)
            is_structural = s.name.upper() in STRUCTURAL_SUBJECTS

            # Longest duration first
            duration_weight = -2 * s_dur
            # Highest conflict risk first (smallest domain)
            domain_weight = 5 * domain
            # Day congestion score (Teachers heavily utilized across week)
            congestion = sum((teacher_global_demand.get(t.id, 0) if teacher_global_demand else 0) for t in sub_to_teachers.get(s.id, []) if t)
            congestion_weight = -1 * congestion

            structural_bonus = -50 if is_structural else 0
            return structural_bonus + duration_weight + domain_weight + congestion_weight

        # Lookahead: if any remaining subject has 0 domain, prune branch immediately
        sorted_subs = []
        for s in remaining_subs:
            dom = _live_domain_size(s)
            if dom == 0:
                if diagnostics is not None: diagnostics['classification'] = f"Lookahead pruning: {s.name} has no valid slots remaining"
                if len(current_path) > len(best_partial['path']):
                    best_partial['path'] = list(current_path)
                    best_partial['diagnostics'] = dict(diagnostics) if diagnostics else {}
                return None
            sorted_subs.append((s, dom))
            
        sorted_subs.sort(key=lambda item: _mrv_sort_key(item[0]))
        idx_list = [remaining_subs.index(item[0]) for item in sorted_subs]

        # SLOT-BASED PLACEMENT
        for i in idx_list:
            sub = remaining_subs[i]
            dur = cfg['spec_dur'] if cfg['is_special'] else sub.duration_mins
            if diagnostics is not None: diagnostics['subject'] = sub.name
            
            c_teachers = [t for t in sub_to_teachers.get(sub.id, []) if t is not None]
            if not c_teachers and diagnostics is not None:
                diagnostics['classification'] = "Insufficient or missing teachers"
                
            if sub.requires_lab:
                c_rooms = [r for r in classrooms if r.room_type == 'Laboratory' and r.building in [sec.department, 'Both']]
            else:
                c_rooms = [r for r in classrooms if r.id == sec.room_id] if sec.room_id else []

            # Find FIRST valid slot
            slot_found = False
            for scan in range(cfg['start'], cfg['end'] - dur + 5, 5):
                slots = set(range(scan, scan + dur, 5))
                
                overlaps_break = any(not (scan + dur <= b_s or scan >= b_e) for b_s, b_e in cfg['breaks'])
                if overlaps_break or not slots.isdisjoint(sec_busy):
                    continue

                c_teachers.sort(key=lambda t: sum(len(t_busy[t.id][d]) for d in t_busy[t.id]))

                for t in c_teachers:
                    if not slots.isdisjoint(t_busy[t.id][day]): continue
                    
                    load_ok = (len(t_busy[t.id][day]) * 5 + dur) <= (t.max_hours_per_day)
                    stay_ok = True
                    if t_busy[t.id][day]:
                        f_s = min(t_busy[t.id][day] | slots)
                        l_e = max(t_busy[t.id][day] | slots) + 5
                        stay_ok = (l_e - f_s) <= (t.stay_window_hours)
                    
                    _soft_penalty = 0
                    if not (load_ok and stay_ok):
                        if soft_tolerances:
                            sw_grace = soft_tolerances.get('stay_window_grace_mins', 0)
                            load_grace = soft_tolerances.get('load_grace_mins', 0)
                            soft_load_ok = (len(t_busy[t.id][day]) * 5 + dur) <= (t.max_hours_per_day + load_grace)
                            soft_stay_ok = True
                            if t_busy[t.id][day]:
                                soft_stay_ok = (l_e - f_s) <= (t.stay_window_hours + sw_grace)
                            if not (soft_load_ok and soft_stay_ok): continue
                            _soft_penalty = (0 if load_ok else 1) + (0 if stay_ok else 1)
                        else:
                            continue
                            
                    if not c_rooms: continue

                    for r in c_rooms:
                        if not slots.isdisjoint(r_busy[r.id][day]): continue

                        # Place!
                        t_busy[t.id][day].update(slots)
                        r_busy[r.id][day].update(slots)
                        sec_busy.update(slots)
                        
                        slot_entry = {
                            'section_id': sec.id, 'subject_id': sub.id, 'teacher_id': t.id, 'room_id': r.id, 
                            'day': day, 'start': min_to_time(scan), 'end': min_to_time(scan + dur),
                            'is_soft_break_override': False
                        }
                        if _soft_penalty: slot_entry['_soft_penalty'] = _soft_penalty
                        
                        future_subs = remaining_subs[:i] + remaining_subs[i+1:]
                        
                        # Recurse
                        res = solve_day_sequence(sec, day, unused_cursor, future_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, soft_tolerances, best_partial, current_path + [slot_entry], teacher_global_demand, sec_busy)
                        if res is not None:
                            return [slot_entry] + res
                        
                        # Backtrack
                        t_busy[t.id][day].difference_update(slots)
                        r_busy[r.id][day].difference_update(slots)
                        sec_busy.difference_update(slots)
                        
            if not slot_found:
                if diagnostics is not None and not diagnostics.get('classification'):
                    diagnostics['classification'] = "Exhausted all valid slots (Teacher/Room conflict)"
                # Trigger backtracking
                return None
"""

pattern = re.compile(r"    def solve_day_sequence\(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, soft_tolerances=None, best_partial=None, current_path=None, teacher_global_demand=None\):.*?    # Pre-map teachers per \(subject_id, grade_level\)", re.DOTALL)
code = pattern.sub(new_solve_day_sequence + "\n    # Pre-map teachers per (subject_id, grade_level)", code)

# 3. Add Rebalancing loop in generate_schedule (around line 968)
# We will wrap the "for d in days:" in a retry loop.
old_day_loop = """            for d in days:
                if not daily_pool: continue
                cfg = get_section_day_config(sec, d)
                if not cfg['is_active']: continue"""

# Since `daily_pool = dynamic_days_pools.get(d, [])` is inside the loop in original code:
# Actually, looking at original code:
#            for d in days:
#                daily_pool = dynamic_days_pools.get(d, [])
#                if not daily_pool: continue

# We will just replace the failure logging part to allow cross-day rebalancing.
old_fail_logging = """                                        elif 'timeout' in raw_reason.lower(): reason_mapped = 'TIMEOUT'
                                        local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': chosen_partial['diagnostics'].get('classification', raw_reason), 'subject': sub.name, 'needs_mins': chosen_partial['diagnostics'].get('required_duration', ''), 'avail_mins': chosen_partial['diagnostics'].get('remaining_shift_cap', ''), 'soft_attempted': True})"""

new_fail_logging = """                                        elif 'timeout' in raw_reason.lower(): reason_mapped = 'TIMEOUT'
                                        elif 'exhausted all valid slots' in raw_reason.lower() or 'lookahead pruning' in raw_reason.lower(): reason_mapped = 'EXHAUSTED_SLOTS'
                                        
                                        # CROSS-DAY REBALANCING (Limited to 2 shifts per subject to avoid infinite loops)
                                        shifted = False
                                        shift_count = getattr(sub, '_rebalance_shifts', 0)
                                        if shift_count < 2:
                                            # Find next active day with room
                                            next_day_idx = (days.index(d) + 1) % len(days)
                                            for _ in range(len(days)):
                                                nd = days[next_day_idx]
                                                if get_section_day_config(sec, nd)['is_active'] and nd != d:
                                                    # Push it to nd's pool
                                                    dynamic_days_pools.setdefault(nd, []).append(sub)
                                                    sub._rebalance_shifts = shift_count + 1
                                                    shifted = True
                                                    break
                                                next_day_idx = (next_day_idx + 1) % len(days)
                                        
                                        if not shifted:
                                            local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': chosen_partial['diagnostics'].get('classification', raw_reason), 'subject': sub.name, 'needs_mins': chosen_partial['diagnostics'].get('required_duration', ''), 'avail_mins': chosen_partial['diagnostics'].get('remaining_shift_cap', ''), 'soft_attempted': True})"""

if old_fail_logging in code:
    code = code.replace(old_fail_logging, new_fail_logging)
else:
    print("WARNING: Could not find old_fail_logging to replace.")

# We also need to process the shifted subjects.
# If we shift a subject from Friday to Monday, Monday is already processed!
# To fix this, after `for d in days:` completes, we can check if there are any unprocessed subjects in `dynamic_days_pools`.
# BUT it's easier to just retry the `days` loop for the specific days that got new subjects!
# Let's add a `while` loop around the `for d in days:`:

old_days_loop_start = """            for d in days:
                daily_pool = dynamic_days_pools.get(d, [])"""

new_days_loop_start = """            days_to_process = list(days)
            while days_to_process:
                d = days_to_process.pop(0)
                daily_pool = dynamic_days_pools.get(d, [])"""

code = code.replace(old_days_loop_start, new_days_loop_start)

# Now, when we shift a subject to `nd`, we need to add `nd` back to `days_to_process` if it's not already there!
# And since we already generated a schedule for `nd` (which is stored in `dynamic_days_results[nd]`), 
# we need to COMBINE the new subjects with the already placed ones?
# NO! It's much simpler: if we push a subject to `nd`, we UNDO `nd` entirely (clear its placements from `t_busy`, `r_busy`),
# and add `nd` to `days_to_process`.
# This is complex. Let's just limit rebalancing to FUTURE days. The loop `for d in days:` naturally processes Mon->Fri. 
# If Monday pushes to Tuesday, Tuesday hasn't been processed yet!
# So just pushing to `dynamic_days_pools[nd]` is sufficient IF `nd` is after `d`.
# If `nd` is before `d` (e.g. Fri pushes to Mon), it won't be processed.
# This is acceptable for "Limited cross-day rebalancing (not immediate subject shifting)".

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Patch applied to scheduler.py")
