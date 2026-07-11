import re

def apply_fixes():
    with open('scheduler.py', 'r', encoding='utf-8') as f:
        code = f.read()
        
    # --- FIX 1: Pass 2 ---
    # Replace t_list
    target_t_list = "t_list = sec_teachers_map.get(m_sub.id, [])"
    replacement_t_list = """m_locked_t_id = next((p.get('teacher_id') for p in current_sch if p['subject_id'] == m_sub.id and p.get('section_id') == sec.id and p.get('teacher_id') is not None), None)
                if m_locked_t_id:
                    t_list = [t for t in sec_teachers_map.get(m_sub.id, []) if t.id == m_locked_t_id]
                else:
                    t_list = sec_teachers_map.get(m_sub.id, [])"""
    code = code.replace(target_t_list, replacement_t_list)
    
    # Replace c_teachers
    target_c_teachers = "c_teachers = sec_teachers_map.get(cand_sub.id, [])"
    replacement_c_teachers = """c_locked_t_id = next((p.get('teacher_id') for p in current_sch if p['subject_id'] == cand_sub.id and p.get('section_id') == sec.id and p.get('teacher_id') is not None), None)
                            if c_locked_t_id:
                                c_teachers = [t for t in sec_teachers_map.get(cand_sub.id, []) if t.id == c_locked_t_id]
                            else:
                                c_teachers = sec_teachers_map.get(cand_sub.id, [])"""
    code = code.replace(target_c_teachers, replacement_c_teachers)
    
    # --- FIX 2: Fifth Pass Intra-Pass ---
    # Add fifth_pass_teacher_lock
    target_fifth_init = """_fifth_pass_recovered = 0
    _unresolvable = []"""
    replacement_fifth_init = """_fifth_pass_recovered = 0
    _unresolvable = []
    fifth_pass_teacher_lock = {}"""
    code = code.replace(target_fifth_init, replacement_fifth_init)
    
    # Update _locked_t_id evaluation
    target_locked_t = """            # Preserve Single-Teacher Ownership constraint
            _locked_t_id = next((_pl.get('teacher_id') for _pl in (best_solution + fifth_pass_placements) if _pl.get('section_id') == _sec.id and _pl.get('subject_id') == _sub.id and _pl.get('teacher_id') is not None), None)

            if _locked_t_id:"""
    replacement_locked_t = """            # Preserve Single-Teacher Ownership constraint
            _locked_t_id = next((_pl.get('teacher_id') for _pl in (best_solution + fifth_pass_placements) if _pl.get('section_id') == _sec.id and _pl.get('subject_id') == _sub.id and _pl.get('teacher_id') is not None), None)
            
            if not _locked_t_id and (_sec.id, _sub.id) in fifth_pass_teacher_lock:
                _locked_t_id = fifth_pass_teacher_lock[(_sec.id, _sub.id)]

            if _locked_t_id:"""
    code = code.replace(target_locked_t, replacement_locked_t)
    
    # Commit the lock on placement
    target_commit = """                            if _sec.id in fp_sec_busy:
                                fp_sec_busy[_sec.id][_day].update(_slots)

                            fifth_pass_placements.append({"""
    replacement_commit = """                            if _sec.id in fp_sec_busy:
                                fp_sec_busy[_sec.id][_day].update(_slots)
                                
                            fifth_pass_teacher_lock[(_sec.id, _sub.id)] = _t.id
                            _elig = [_t] # Restrict eligibility for subsequent loops for this item

                            fifth_pass_placements.append({"""
    code = code.replace(target_commit, replacement_commit)

    # --- FIX 3: Final Safety Net ---
    target_invariant = """    # FINAL PRE-COMMIT VALIDATION (Invariant Enforcer)
    final_placed_counts = {}"""
    replacement_invariant = """    # FINAL PRE-COMMIT VALIDATION (Invariant Enforcer)
    final_teacher_counts = {}
    for p in (best_solution or []):
        s_id = p.get('section_id')
        sub_id = p.get('subject_id')
        t_id = p.get('teacher_id')
        if s_id and sub_id and t_id:
            final_teacher_counts.setdefault(s_id, {})
            final_teacher_counts[s_id].setdefault(sub_id, set())
            final_teacher_counts[s_id][sub_id].add(t_id)
            if len(final_teacher_counts[s_id][sub_id]) > 1:
                raise Exception(f"INVARIANT VIOLATION: Multiple teachers {final_teacher_counts[s_id][sub_id]} assigned to subject_id {sub_id} in section {s_id}")

    final_placed_counts = {}"""
    code = code.replace(target_invariant, replacement_invariant)

    with open('scheduler.py', 'w', encoding='utf-8') as f:
        f.write(code)

if __name__ == '__main__':
    apply_fixes()
