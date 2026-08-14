import json
from models import Teacher, Subject, Classroom, Section, ScheduleRun, db

def gl_match(req_gl, target_gl_str):
    if not target_gl_str: return True
    def norm(g): 
        if g is None: return ""
        return str(g).strip().upper().replace('GRADE', '').strip()
    req = norm(req_gl)
    if not req: return True
    targets = [norm(g) for g in str(target_gl_str).split(',') if norm(g)]
    
    if "ALL JHS" in str(target_gl_str).upper() and req in ['7', '8', '9', '10']: return True
    if "ALL SHS" in str(target_gl_str).upper() and req in ['11', '12']: return True
    if "ALL" in str(target_gl_str).upper(): return True
    
    return req in targets

def time_to_min(t_str):
    if not t_str: return 0
    try:
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
    except:
        return 0

def generate_suggestions(run_id):
    run = ScheduleRun.query.get(run_id)
    if not run or not run.conflict_log:
        return {}
        
    try:
        log_data = json.loads(run.conflict_log)
    except:
        return {}

    best_solution = log_data.get('best_solution', [])
    trace = log_data.get('trace', [])
    resolutions = log_data.get('resolutions', {})
    
    # 1. Compute teacher active workloads and busy times from best_solution
    teacher_workloads = {} # teacher_id -> assigned minutes
    
    for entry in best_solution:
        if not isinstance(entry, dict): continue
        t_id = entry.get('teacher_id')
        if not t_id: continue
        
        day = entry.get('day')
        start = entry.get('start')
        end = entry.get('end')
        
        if not (day and start and end): continue
        
        s_m = time_to_min(start)
        e_m = time_to_min(end)
        dur = e_m - s_m
        
        if t_id not in teacher_workloads:
            teacher_workloads[t_id] = 0
        
        teacher_workloads[t_id] += dur

    # Get all teachers and subjects
    teachers = Teacher.query.filter_by(is_active=True).all()
    subjects = {s.id: s for s in Subject.query.all()}
    
    suggestions_map = {} # trace index -> suggestions dict
    
    for i, conflict in enumerate(trace):
        reason_code = conflict.get('reason_code', '')
        reason_raw = conflict.get('reason_raw', '')
        sub_id = conflict.get('subject_id')
        sec_grade = str(conflict.get('grade', ''))
        sub_name = conflict.get('subject_name', conflict.get('subject', 'Unknown Subject'))
        needed_mins = conflict.get('needs_mins', 0)
        
        suggestions = {
            'suggested_teachers': [],
            'suggested_actions': []
        }
        
        sub = subjects.get(sub_id) if sub_id else None
        
        if sub and (reason_code in ['NO_ELIGIBLE_TEACHER', 'TEACHER_OVERLOAD', 'TEACHER_SCHEDULE_CONFLICT', 'MISSING_REQUIRED_SUBJECT', 'EARLY_FEASIBILITY_FAILED'] or 'Unplaceable' in reason_raw or 'overload' in reason_raw.lower() or 'conflict' in reason_raw.lower() or 'missing' in reason_raw.lower()):
            
            # Find qualified teachers
            for t in teachers:
                reasons = []
                is_qualified = False
                
                # 1. Subject qualification
                if sub.name.strip() in [s_name.strip() for s_name in (t.subjects or '').split(',')]:
                    # 2. Grade / Dept qualification
                    if sub.department == 'SHS':
                        if (gl_match(sec_grade, t.grade_levels) or t.department == 'Both' or getattr(t, 'is_hybrid', False)) and (t.department in ['SHS', 'Both'] or getattr(t, 'is_hybrid', False)):
                            is_qualified = True
                    else:
                        if (gl_match(sec_grade, t.grade_levels) or t.department == 'Both') and (t.department in ['JHS', 'Both']):
                            is_qualified = True
                
                max_mins = (t.max_hours_per_day or 360) * 5
                current_load = teacher_workloads.get(t.id, 0)
                rem_mins = max_mins - current_load
                
                if is_qualified:
                    reasons.append(f"Qualified for {sub.name} (Grade {sec_grade}).")
                    
                    if rem_mins >= needed_mins:
                        reasons.append(f"Remaining weekly load: {round(rem_mins/60, 1)} hours.")
                        suggestions['suggested_teachers'].append({
                            'name': t.name,
                            'reasons': reasons,
                            'is_recommended': True
                        })
                    else:
                        reasons.append(f"Already at maximum workload ({int(current_load)} / {int(max_mins)} mins).")
                        suggestions['suggested_teachers'].append({
                            'name': t.name,
                            'reasons': reasons,
                            'is_recommended': False
                        })
            
            # Sort suggested teachers: recommended first, then by remaining load
            suggestions['suggested_teachers'].sort(key=lambda x: (not x['is_recommended'], x['name']))
            
            # Limit to top 5 recommended to avoid clutter, keep all non-recommended
            rec_t = [t for t in suggestions['suggested_teachers'] if t['is_recommended']][:5]
            non_rec_t = [t for t in suggestions['suggested_teachers'] if not t['is_recommended']]
            suggestions['suggested_teachers'] = rec_t + non_rec_t
            
            if len(rec_t) > 0:
                suggestions['suggested_actions'].append("Review teacher assignments for this subject.")
                suggestions['suggested_actions'].append("Assign one of the recommended qualified teachers.")
            else:
                suggestions['suggested_actions'].append(f"No available qualified teachers exist for {sub_name} (Grade {sec_grade}).")
                suggestions['suggested_actions'].append("Hire a new teacher or add qualifications to existing teachers.")
                suggestions['suggested_actions'].append("Consider increasing max workload for existing qualified teachers.")
        
        if suggestions['suggested_teachers'] or suggestions['suggested_actions']:
            assigned_res = resolutions.get(str(i))
            if isinstance(assigned_res, dict):
                suggestions['assigned_resolution'] = assigned_res.get('teacher_name')
            else:
                suggestions['assigned_resolution'] = assigned_res
            suggestions_map[i] = suggestions
            
    return suggestions_map
