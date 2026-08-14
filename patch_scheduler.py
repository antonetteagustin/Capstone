import re

def patch_file(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        code = f.read()

    inject_counters = """
# --- TEMPORARY DIAGNOSTIC COUNTERS ---
tle_day_flex_attempts = 0
tle_day_flex_successes = 0
tle_relocations_attempted = 0
tle_relocations_successful = 0
teacher_swaps_attempted = 0
teacher_swaps_successful = 0
teacher_swaps_rolled_back = 0
"""
    
    code = inject_counters + code
    
    tle_target_1 = """        # Always start from the first active day (Monday) for all TLE batches
        target_days = days[:freq]
        if not target_days: continue
        
        template_d = target_days[0]"""
    
    tle_repl_1 = """        import itertools
        day_combinations = list(itertools.combinations(days, freq))
        if not day_combinations: continue
        
        template_d = days[0]"""
        
    code = code.replace(tle_target_1, tle_repl_1)

    old_loop_block = """        for start_m in rotated_slots:
            end_m = start_m + dur_eff
            
            all_days_valid = True
            batch_candidate_placements = []
            batch_candidate_t_usage = {}
            batch_candidate_r_usage = {}
            
            temp_t_global_add_all = {}
            
            for d in target_days:
                # 1. Check if sections can support this block
                valid_sections = True
                for sec in b_secs:
                    cfg_sec = get_section_day_config(sec, d)
                    if start_m < cfg_sec['start'] or end_m > cfg_sec['end']:
                        valid_sections = False; break
                    if any(not (end_m <= bs_s or start_m >= bs_e) for bs_s, bs_e in cfg_sec['breaks'] + cfg_sec.get('blocked_slots', [])):
                        valid_sections = False; break
                if not valid_sections: 
                    all_days_valid = False
                    break

                # 2. Check if we have available teachers and rooms for ALL sub specializations in this block
                day_placements = []
                temp_used_t = set()
                temp_used_r = set()
                resources_valid = True
                
                temp_t_daily_add = {}

                for sub in tle_subs:
                    raw_t_list = tle_sub_to_teachers.get(sub.id, [])
                    t_list = [t for t in raw_t_list if gl_match(str(batch.grade_level), t.grade_levels)]
                    
                    def get_load(t_obj):
                        return tle_t_global_mins.get(t_obj.id, 0) + temp_t_global_add_all.get(t_obj.id, 0)
                        
                    sorted_t_list = sorted(t_list, key=get_load)
                    
                    chosen_t = None
                    for t in sorted_t_list:
                        is_free = True
                        for m in range(start_m, end_m, 5):
                            if t.id in used_teachers.get((d, m), set()) or t.id in temp_used_t:
                                is_free = False; break
                        
                        if is_free:
                            t_daily = tle_t_daily_mins.get(t.id, {}).get(d, 0) + temp_t_daily_add.get(t.id, 0)
                            if getattr(t, 'max_hours_per_day', 0) > 0 and (t_daily + dur_eff) > getattr(t, 'max_hours_per_day', 0):
                                is_free = False
                                
                        if is_free:
                            chosen_t = t
                            temp_t_global_add_all[t.id] = temp_t_global_add_all.get(t.id, 0) + dur_eff
                            temp_t_daily_add[t.id] = temp_t_daily_add.get(t.id, 0) + dur_eff
                            break
                    
                    if not chosen_t:
                        resources_valid = False; break
                    
                    r = sub.lab_room
                    if not r:
                        r = next((cr for cr in classrooms if cr.room_type == 'Laboratory'), None)
                        if not r: r = classrooms[0] if classrooms else None
                    
                    if r:
                        is_free_r = True
                        for m in range(start_m, end_m, 5):
                            if r.id in used_rooms.get((d, m), set()) or r.id in temp_used_r:
                                is_free_r = False; break
                        if not is_free_r:
                            alt_r = None
                            for cr in classrooms:
                                if cr.room_type == 'Laboratory' and cr.id != r.id:
                                    free = True
                                    for m in range(start_m, end_m, 5):
                                        if cr.id in used_rooms.get((d, m), set()) or cr.id in temp_used_r:
                                            free = False; break
                                    if free:
                                        alt_r = cr; break
                            if alt_r: r = alt_r
                            else: resources_valid = False; break
                    
                    if not resources_valid: break

                    temp_used_t.add(chosen_t.id)
                    if r: temp_used_r.add(r.id)
                    
                    day_placements.append({
                        'batch_id': batch.id,
                        'section_id': None,
                        'subject_id': sub.id,
                        'subject_name': sub.name,
                        'teacher_id': chosen_t.id,
                        'room_id': r.id if r else None,
                        'day': d,
                        'start': min_to_time(start_m),
                        'end': min_to_time(end_m),
                        'is_soft_break_override': False,
                        'is_pinned': False,
                        'is_tle': True
                    })
                
                if not resources_valid:
                    all_days_valid = False
                    break
                    
                batch_candidate_placements.extend(day_placements)
                batch_candidate_t_usage[d] = temp_used_t
                batch_candidate_r_usage[d] = temp_used_r

            if all_days_valid:
                for d in target_days:
                    batch_locks[d] = start_m
                    for m in range(start_m, end_m, 5):
                        used_teachers.setdefault((d, m), set()).update(batch_candidate_t_usage[d])
                        used_rooms.setdefault((d, m), set()).update(batch_candidate_r_usage[d])
                    for t_id in batch_candidate_t_usage[d]:
                        tle_t_global_mins[t_id] += dur_eff
                        tle_t_daily_mins[t_id][d] += dur_eff
                        
                global_batch_placements.extend(batch_candidate_placements)
                placed_blocks = freq
                batch_scheduled = True
                break"""
                
    new_loop_block = """        for start_m in rotated_slots:
            end_m = start_m + dur_eff
            
            for target_days in day_combinations:
                global tle_day_flex_attempts, tle_day_flex_successes
                if len(day_combinations) > 1:
                    tle_day_flex_attempts += 1
                all_days_valid = True
                batch_candidate_placements = []
                batch_candidate_t_usage = {}
                batch_candidate_r_usage = {}
                
                temp_t_global_add_all = {}
                
                for d in target_days:
                    # 1. Check if sections can support this block
                    valid_sections = True
                    for sec in b_secs:
                        cfg_sec = get_section_day_config(sec, d)
                        if start_m < cfg_sec['start'] or end_m > cfg_sec['end']:
                            valid_sections = False; break
                        if any(not (end_m <= bs_s or start_m >= bs_e) for bs_s, bs_e in cfg_sec['breaks'] + cfg_sec.get('blocked_slots', [])):
                            valid_sections = False; break
                    if not valid_sections: 
                        all_days_valid = False
                        break

                    # 2. Check if we have available teachers and rooms for ALL sub specializations in this block
                    day_placements = []
                    temp_used_t = set()
                    temp_used_r = set()
                    resources_valid = True
                    
                    temp_t_daily_add = {}

                    for sub in tle_subs:
                        raw_t_list = tle_sub_to_teachers.get(sub.id, [])
                        t_list = [t for t in raw_t_list if gl_match(str(batch.grade_level), t.grade_levels)]
                        
                        def get_load(t_obj):
                            return tle_t_global_mins.get(t_obj.id, 0) + temp_t_global_add_all.get(t_obj.id, 0)
                            
                        sorted_t_list = sorted(t_list, key=get_load)
                        
                        chosen_t = None
                        for t in sorted_t_list:
                            is_free = True
                            for m in range(start_m, end_m, 5):
                                if t.id in used_teachers.get((d, m), set()) or t.id in temp_used_t:
                                    is_free = False; break
                            
                            if is_free:
                                t_daily = tle_t_daily_mins.get(t.id, {}).get(d, 0) + temp_t_daily_add.get(t.id, 0)
                                if getattr(t, 'max_hours_per_day', 0) > 0 and (t_daily + dur_eff) > getattr(t, 'max_hours_per_day', 0):
                                    is_free = False
                                    
                            if is_free:
                                chosen_t = t
                                temp_t_global_add_all[t.id] = temp_t_global_add_all.get(t.id, 0) + dur_eff
                                temp_t_daily_add[t.id] = temp_t_daily_add.get(t.id, 0) + dur_eff
                                break
                        
                        if not chosen_t:
                            resources_valid = False; break
                        
                        r = sub.lab_room
                        if not r:
                            r = next((cr for cr in classrooms if cr.room_type == 'Laboratory'), None)
                            if not r: r = classrooms[0] if classrooms else None
                        
                        if r:
                            is_free_r = True
                            for m in range(start_m, end_m, 5):
                                if r.id in used_rooms.get((d, m), set()) or r.id in temp_used_r:
                                    is_free_r = False; break
                            if not is_free_r:
                                alt_r = None
                                for cr in classrooms:
                                    if cr.room_type == 'Laboratory' and cr.id != r.id:
                                        free = True
                                        for m in range(start_m, end_m, 5):
                                            if cr.id in used_rooms.get((d, m), set()) or cr.id in temp_used_r:
                                                free = False; break
                                        if free:
                                            alt_r = cr; break
                                if alt_r: r = alt_r
                                else: resources_valid = False; break
                        
                        if not resources_valid: break

                        temp_used_t.add(chosen_t.id)
                        if r: temp_used_r.add(r.id)
                        
                        day_placements.append({
                            'batch_id': batch.id,
                            'section_id': None,
                            'subject_id': sub.id,
                            'subject_name': sub.name,
                            'teacher_id': chosen_t.id,
                            'room_id': r.id if r else None,
                            'day': d,
                            'start': min_to_time(start_m),
                            'end': min_to_time(end_m),
                            'is_soft_break_override': False,
                            'is_pinned': False,
                            'is_tle': True
                        })
                    
                    if not resources_valid:
                        all_days_valid = False
                        break
                        
                    batch_candidate_placements.extend(day_placements)
                    batch_candidate_t_usage[d] = temp_used_t
                    batch_candidate_r_usage[d] = temp_used_r

                if all_days_valid:
                    for d in target_days:
                        batch_locks[d] = start_m
                        for m in range(start_m, end_m, 5):
                            used_teachers.setdefault((d, m), set()).update(batch_candidate_t_usage[d])
                            used_rooms.setdefault((d, m), set()).update(batch_candidate_r_usage[d])
                        for t_id in batch_candidate_t_usage[d]:
                            tle_t_global_mins[t_id] += dur_eff
                            tle_t_daily_mins[t_id][d] += dur_eff
                            
                    global_batch_placements.extend(batch_candidate_placements)
                    placed_blocks = freq
                    batch_scheduled = True
                    if len(day_combinations) > 1 and list(target_days) != days[:freq]:
                        tle_day_flex_successes += 1
                        print(f"TLE DAY FLEX SUCCESS: Batch {batch.id} placed on {target_days} instead of {days[:freq]} at {min_to_time(start_m)}-{min_to_time(end_m)}")
                    break
            if batch_scheduled:
                break"""
    
    code = code.replace(old_loop_block, new_loop_block)

    helper_functions = """
def _attempt_teacher_swap_transactional(target_sec, target_sub, locked_t_id, sch_list, elig_list, tp_t_busy_matrix, tp_r_busy_matrix, tp_s_busy_matrix, ignore_db_state):
    global teacher_swaps_attempted, teacher_swaps_successful, teacher_swaps_rolled_back
    teacher_swaps_attempted += 1
    
    old_placements = []
    old_placements_indices = []
    for idx, p in enumerate(sch_list):
        if p.get('teacher_id') == locked_t_id and p.get('subject_id') == target_sub.id and p.get('section_id') == target_sec.id:
            old_placements.append(dict(p))
            old_placements_indices.append(idx)
            
    for cand in elig_list:
        if cand.id == locked_t_id: continue
        
        cand_busy = False
        for p in old_placements:
            p_s_min = time_to_min(p['start'])
            p_e_min = time_to_min(p['end'])
            m_slots = set(range(p_s_min, p_e_min, 5))
            if not m_slots.isdisjoint(tp_t_busy_matrix.get(cand.id, {}).get(p['day'], set())):
                cand_busy = True; break
            if not check_resource_availability(cand.id, p['day'], p['start'], 'teacher', p['end'], ignore_db=ignore_db_state):
                cand_busy = True; break
                
        if not cand_busy:
            for p, p_idx in zip(old_placements, old_placements_indices):
                p_s_min = time_to_min(p['start'])
                p_e_min = time_to_min(p['end'])
                m_slots = set(range(p_s_min, p_e_min, 5))
                
                if locked_t_id in tp_t_busy_matrix:
                    tp_t_busy_matrix[locked_t_id][p['day']].difference_update(m_slots)
                    
                tp_t_busy_matrix.setdefault(cand.id, {})
                tp_t_busy_matrix[cand.id].setdefault(p['day'], set())
                tp_t_busy_matrix[cand.id][p['day']].update(m_slots)
                
                sch_list[p_idx]['teacher_id'] = cand.id
                sch_list[p_idx]['reason'] = f"Swapped teacher ownership from {locked_t_id} to {cand.id}"
            
            teacher_swaps_successful += 1
            print(f"TEACHER SWAP SUCCESS: Section {target_sec.name}, Subject {target_sub.name}, Old: {locked_t_id}, New: {cand.id}, Swapped sessions: {len(old_placements)}")
            return cand.id
            
    teacher_swaps_rolled_back += 1
    return None
    
def _attempt_tle_relocation_transactional(blocked_day, blocked_start_min, blocked_end_min, sch_list, tp_t_busy_matrix, tp_r_busy_matrix, tp_s_busy_matrix, days, ignore_db_state):
    global tle_relocations_attempted, tle_relocations_successful
    blocking_batch_id = None
    for p in sch_list:
        if p.get('is_tle') and p.get('day') == blocked_day:
            ps = time_to_min(p['start'])
            pe = time_to_min(p['end'])
            if max(blocked_start_min, ps) < min(blocked_end_min, pe):
                blocking_batch_id = p.get('batch_id')
                break
                
    if not blocking_batch_id:
        return False
        
    tle_relocations_attempted += 1
    
    batch_placements = [p for p in sch_list if p.get('batch_id') == blocking_batch_id]
    if not batch_placements: return False
    
    orig_days = set(p['day'] for p in batch_placements)
    freq = len(orig_days)
    
    sample_start = batch_placements[0]['start']
    sample_end = batch_placements[0]['end']
    s_min = time_to_min(sample_start)
    e_min = time_to_min(sample_end)
    
    m_slots = set(range(s_min, e_min, 5))
    for p in batch_placements:
        d = p['day']
        t_id = p.get('teacher_id')
        r_id = p.get('room_id')
        if t_id and t_id in tp_t_busy_matrix: tp_t_busy_matrix[t_id][d].difference_update(m_slots)
        if r_id and r_id in tp_r_busy_matrix: tp_r_busy_matrix[r_id][d].difference_update(m_slots)
        
    sec_ids = set(p.get('section_id') for p in batch_placements if p.get('section_id'))
    
    for sec_id in sec_ids:
        if sec_id in tp_s_busy_matrix:
            for d in orig_days:
                tp_s_busy_matrix[sec_id][d].difference_update(m_slots)
                
    import itertools
    possible_combos = list(itertools.combinations(days, freq))
    
    success = False
    new_days = None
    for combo in possible_combos:
        if set(combo) == orig_days: continue
        
        combo_valid = True
        for d in combo:
            for sec_id in sec_ids:
                if not m_slots.isdisjoint(tp_s_busy_matrix.get(sec_id, {}).get(d, set())):
                    combo_valid = False; break
            if not combo_valid: break
            
            for p in batch_placements:
                if p['day'] == list(orig_days)[0]:
                    t_id = p.get('teacher_id')
                    r_id = p.get('room_id')
                    if t_id and not m_slots.isdisjoint(tp_t_busy_matrix.get(t_id, {}).get(d, set())):
                        combo_valid = False; break
                    if r_id and not m_slots.isdisjoint(tp_r_busy_matrix.get(r_id, {}).get(d, set())):
                        combo_valid = False; break
                    if t_id and not check_resource_availability(t_id, d, sample_start, 'teacher', sample_end, ignore_db=ignore_db_state):
                        combo_valid = False; break
                    if r_id and not check_resource_availability(r_id, d, sample_start, 'room', sample_end, ignore_db=ignore_db_state):
                        combo_valid = False; break
            if not combo_valid: break
            
        if combo_valid:
            if blocked_day not in combo:
                success = True
                new_days = combo
                break
                
    if success:
        tle_relocations_successful += 1
        print(f"TLE RELOCATION SUCCESS: Batch {blocking_batch_id} old {list(orig_days)} new {list(new_days)} time {sample_start}-{sample_end}")
        
        sub_to_template = {}
        for p in batch_placements:
            if p['subject_id'] not in sub_to_template:
                sub_to_template[p['subject_id']] = dict(p)
                
        sch_list[:] = [p for p in sch_list if p.get('batch_id') != blocking_batch_id]
        
        for sub_id, tmpl in sub_to_template.items():
            for d in new_days:
                new_p = dict(tmpl)
                new_p['day'] = d
                sch_list.append(new_p)
                
                t_id = new_p.get('teacher_id')
                r_id = new_p.get('room_id')
                sec_id = new_p.get('section_id')
                
                if t_id:
                    tp_t_busy_matrix.setdefault(t_id, {})
                    tp_t_busy_matrix[t_id].setdefault(d, set()).update(m_slots)
                if r_id:
                    tp_r_busy_matrix.setdefault(r_id, {})
                    tp_r_busy_matrix[r_id].setdefault(d, set()).update(m_slots)
                if sec_id:
                    tp_s_busy_matrix.setdefault(sec_id, {})
                    tp_s_busy_matrix[sec_id].setdefault(d, set()).update(m_slots)
                    
        return True
    else:
        for p in batch_placements:
            d = p['day']
            t_id = p.get('teacher_id')
            r_id = p.get('room_id')
            if t_id: tp_t_busy_matrix.setdefault(t_id, {})[d].update(m_slots)
            if r_id: tp_r_busy_matrix.setdefault(r_id, {})[d].update(m_slots)
        for sec_id in sec_ids:
            if sec_id:
                for d in orig_days:
                    tp_s_busy_matrix.setdefault(sec_id, {})[d].update(m_slots)
        return False
"""
    code = code.replace("def _generate_schedule_single_attempt(", helper_functions + "\ndef _generate_schedule_single_attempt(")

    old_p5_elig = """            _elig = apply_adviser_rule(teachers_by_sub_gl.get(_sub.id, {}).get(str(_sec.grade_level), []), _sec)
            
            _locked_t_id = next((_pl.get('teacher_id') for _pl in (best_solution + fifth_pass_placements) if _pl.get('section_id') == _sec.id and _pl.get('subject_id') == _sub.id and _pl.get('teacher_id') is not None), None)"""
            
    new_p5_elig = """            _elig = apply_adviser_rule(teachers_by_sub_gl.get(_sub.id, {}).get(str(_sec.grade_level), []), _sec)
            _full_elig = list(_elig)
            
            _locked_t_id = next((_pl.get('teacher_id') for _pl in (best_solution + fifth_pass_placements) if _pl.get('section_id') == _sec.id and _pl.get('subject_id') == _sub.id and _pl.get('teacher_id') is not None), None)"""
            
    code = code.replace(old_p5_elig, new_p5_elig)
    
    old_p5_after_placed = """                    if placed: break
                
                if not placed:
                    still_missing.append(_r)"""
                    
    new_p5_after_placed = """                    if placed: break
                
                if not placed and _locked_t_id:
                    new_t_id = _attempt_teacher_swap_transactional(_sec, _sub, _locked_t_id, best_solution + fifth_pass_placements, _full_elig, tp_t_busy, tp_r_busy, tp_s_busy, ignore_db_state)
                    if new_t_id:
                        _locked_t_id = new_t_id
                        fifth_pass_teacher_lock[(_sec.id, _sub.id)] = new_t_id
                        _elig = [_t for _t in teachers if _t.id == new_t_id]
                        for day in days:
                            if placed: break
                            if day in p5_day_counts and _sub.id in p5_day_counts[day]: continue
                            
                            for s_m in range(_sec_cfg['start'], _sec_cfg['end'] - _sub.duration_mins + 5, 5):
                                e_m = s_m + _sub.duration_mins
                                if _overlaps_break(s_m, e_m, _sec_cfg['breaks'] + _sec_cfg.get('blocked_slots', [])): continue
                                
                                m_slots = set(range(s_m, e_m, 5))
                                if not m_slots.isdisjoint(tp_s_busy.get(_sec.id, {}).get(day, set())): continue
                                
                                for t in _elig:
                                    if not m_slots.isdisjoint(tp_t_busy.get(t.id, {}).get(day, set())): continue
                                    t_avail = check_resource_availability(t.id, day, min_to_time(s_m), 'teacher', min_to_time(e_m), ignore_db=ignore_db_state)
                                    if not t_avail: continue
                                    
                                    placed = True
                                    r_m = None
                                    if _sub.lab_room:
                                        if m_slots.isdisjoint(tp_r_busy.get(_sub.lab_room.id, {}).get(day, set())):
                                            r_avail = check_resource_availability(_sub.lab_room.id, day, min_to_time(s_m), 'room', min_to_time(e_m), ignore_db=ignore_db_state)
                                            if r_avail: r_m = _sub.lab_room.id
                                    
                                    fifth_pass_placements.append({
                                        'section_id': _sec.id, 'subject_id': _sub.id, 'subject_name': _sub.name,
                                        'teacher_id': t.id, 'room_id': r_m, 'day': day,
                                        'start': min_to_time(s_m), 'end': min_to_time(e_m), 'is_pinned': False
                                    })
                                    tp_s_busy[_sec.id][day].update(m_slots)
                                    tp_t_busy[t.id][day].update(m_slots)
                                    if r_m: tp_r_busy[r_m][day].update(m_slots)
                                    p5_day_counts.setdefault(day, set()).add(_sub.id)
                                    m['actual'] += 1
                                    m['deficit'] -= 1
                                    if m['deficit'] <= 0: m['status'] = 'DELIVERED'
                                    break
                                    
                if not placed:
                    tle_relocated = False
                    for day in days:
                        if tle_relocated: break
                        if day in p5_day_counts and _sub.id in p5_day_counts[day]: continue
                        
                        for s_m in range(_sec_cfg['start'], _sec_cfg['end'] - _sub.duration_mins + 5, 5):
                            e_m = s_m + _sub.duration_mins
                            if _overlaps_break(s_m, e_m, _sec_cfg['breaks'] + _sec_cfg.get('blocked_slots', [])): continue
                            
                            m_slots = set(range(s_m, e_m, 5))
                            
                            if not m_slots.isdisjoint(tp_s_busy.get(_sec.id, {}).get(day, set())):
                                relocated = _attempt_tle_relocation_transactional(day, s_m, e_m, best_solution + fifth_pass_placements, tp_t_busy, tp_r_busy, tp_s_busy, days, ignore_db_state)
                                if relocated:
                                    tle_relocated = True
                                    break
                    
                    if tle_relocated:
                        for day in days:
                            if placed: break
                            if day in p5_day_counts and _sub.id in p5_day_counts[day]: continue
                            
                            for s_m in range(_sec_cfg['start'], _sec_cfg['end'] - _sub.duration_mins + 5, 5):
                                e_m = s_m + _sub.duration_mins
                                if _overlaps_break(s_m, e_m, _sec_cfg['breaks'] + _sec_cfg.get('blocked_slots', [])): continue
                                
                                m_slots = set(range(s_m, e_m, 5))
                                if not m_slots.isdisjoint(tp_s_busy.get(_sec.id, {}).get(day, set())): continue
                                
                                for t in _elig:
                                    if not m_slots.isdisjoint(tp_t_busy.get(t.id, {}).get(day, set())): continue
                                    t_avail = check_resource_availability(t.id, day, min_to_time(s_m), 'teacher', min_to_time(e_m), ignore_db=ignore_db_state)
                                    if not t_avail: continue
                                    
                                    placed = True
                                    r_m = None
                                    if _sub.lab_room:
                                        if m_slots.isdisjoint(tp_r_busy.get(_sub.lab_room.id, {}).get(day, set())):
                                            r_avail = check_resource_availability(_sub.lab_room.id, day, min_to_time(s_m), 'room', min_to_time(e_m), ignore_db=ignore_db_state)
                                            if r_avail: r_m = _sub.lab_room.id
                                    
                                    fifth_pass_placements.append({
                                        'section_id': _sec.id, 'subject_id': _sub.id, 'subject_name': _sub.name,
                                        'teacher_id': t.id, 'room_id': r_m, 'day': day,
                                        'start': min_to_time(s_m), 'end': min_to_time(e_m), 'is_pinned': False
                                    })
                                    tp_s_busy[_sec.id][day].update(m_slots)
                                    tp_t_busy[t.id][day].update(m_slots)
                                    if r_m: tp_r_busy[r_m][day].update(m_slots)
                                    p5_day_counts.setdefault(day, set()).add(_sub.id)
                                    m['actual'] += 1
                                    m['deficit'] -= 1
                                    if m['deficit'] <= 0: m['status'] = 'DELIVERED'
                                    break
                
                if not placed:
                    still_missing.append(_r)"""
                    
    code = code.replace(old_p5_after_placed, new_p5_after_placed)

    old_return_1 = """        duration = round(time.time() - start_time_proc, 4)
        if commit:"""
        
    new_return_1 = """        duration = round(time.time() - start_time_proc, 4)
        global tle_day_flex_attempts, tle_day_flex_successes, tle_relocations_attempted, tle_relocations_successful, teacher_swaps_attempted, teacher_swaps_successful, teacher_swaps_rolled_back
        print("\\n=== FLEXIBILITY DIAGNOSTICS ===")
        print(f"tle_day_flex_attempts: {tle_day_flex_attempts}")
        print(f"tle_day_flex_successes: {tle_day_flex_successes}")
        print(f"tle_relocations_attempted: {tle_relocations_attempted}")
        print(f"tle_relocations_successful: {tle_relocations_successful}")
        print(f"teacher_swaps_attempted: {teacher_swaps_attempted}")
        print(f"teacher_swaps_successful: {teacher_swaps_successful}")
        print(f"teacher_swaps_rolled_back: {teacher_swaps_rolled_back}")
        print("===============================\\n")
        if commit:"""
        
    code = code.replace(old_return_1, new_return_1)
    
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(code)

if __name__ == '__main__':
    patch_file('scheduler.py')
