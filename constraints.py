# constraints.py
import collections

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
    
    for t in targets:
        if req == t or (len(req) >= 1 and req in t):
            return True
    return False

import re

def normalize_track(track_val):
    if not track_val:
        return []
    val = str(track_val)
    # Remove brackets
    val = val.replace('[', '').replace(']', '')
    # Remove quotes
    val = val.replace('"', '').replace("'", "")
    # Replace separators with comma
    val = re.sub(r'[,;/]', ',', val)
    # Split, strip, uppercase
    return [t.strip().upper() for t in val.split(',') if t.strip()]

import re

def normalize_track(track_val):
    if not track_val:
        return []
    val = str(track_val).upper()
    # Remove brackets
    val = val.replace('[', '').replace(']', '')
    # Remove quotes
    val = val.replace('"', '').replace("'", "")
    # Replace separators with comma
    val = re.sub(r'[,;/]', ',', val)
    
    # Specific normalization for TVL-ICT variants
    val = re.sub(r'\bTVL\s*[-_]?\s*ICT\b', 'TVL-ICT', val)
    
    # Split, strip, uppercase
    return [t.strip() for t in val.split(',') if t.strip()]

def track_match(req_track, target_track_str):
    targets = normalize_track(target_track_str)
    if not targets or "N/A" in targets or "ALL" in targets or "NONE" in targets:
        return True
    
    reqs = normalize_track(req_track)
    if not reqs:
        return False
        
    for r in reqs:
        if r in targets:
            return True
    return False


def is_subject_qualified(teacher, subject_name):
    """
    Checks if a teacher is qualified for a subject using strict match logic from the scheduler.
    """
    sub_clean = subject_name.strip()
    t_subs = [s.strip() for s in (teacher.subjects or '').split(',')]
    if getattr(teacher, 'assigned_shs_subject', None):
        t_subs.append(teacher.assigned_shs_subject.strip())
    return sub_clean in t_subs

def check_teacher_placement(teacher, t_busy_day, cursor, dur, load_grace=0, sw_grace=0, return_reason=False):
    """
    Validates if a teacher can take a class of `dur` minutes starting at `cursor` on a specific day.
    Enforces max_hours_per_day and stay_window_hours.
    `t_busy_day` is a set of 5-minute block integers.
    """
    used_mins = len(t_busy_day) * 5
    
    # 0-Load Strict Invalidation
    if getattr(teacher, 'max_hours_per_day', 0) <= 0:
        return (False, "Teacher is inactive (0 max hours per day)") if return_reason else False
        
    # Daily Load Check
    if (used_mins + dur) > (teacher.max_hours_per_day + load_grace):
        return (False, "Teacher Max Daily Hours Exceeded") if return_reason else False
        
    # Stay Window Check
    if not t_busy_day:
        # If no existing schedule, the stay window will just be `dur`
        is_ok = dur <= (teacher.stay_window_hours + sw_grace)
        if not is_ok:
            return (False, "Teacher Stay Window Exceeded") if return_reason else False
        return (True, "") if return_reason else True
        
    f_s = min(t_busy_day)
    l_e = max(t_busy_day) + 5
    projected_stay_mins = max(l_e, cursor + dur) - min(f_s, cursor)
    
    if projected_stay_mins > (teacher.stay_window_hours + sw_grace):
        return (False, "Teacher Stay Window Exceeded") if return_reason else False
        
    return (True, "") if return_reason else True

def get_teacher_remaining_weekly_capacity(teacher, t_busy):
    """
    Computes a rough total of remaining weekly capacity (in minutes) for the recommendation engine.
    t_busy is a dict mapping day -> set of 5-minute block ints.
    """
    total_remaining = 0
    for day, busy_set in t_busy.items():
        used_mins = len(busy_set) * 5
        max_daily = teacher.max_hours_per_day
        if max_daily > used_mins:
            total_remaining += (max_daily - used_mins)
    return total_remaining

def is_teacher_eligible_for_shs(teacher, subject_name, grade_level):
    """
    Used by recommendation engine and scheduler to determine base eligibility for an SHS subject.
    Checks department, hybrid status, grade level, and exact subject matching.
    """
    if not is_subject_qualified(teacher, subject_name):
        return False
    
    is_shs_dept = teacher.department in ['SHS', 'Both']
    is_hybrid = getattr(teacher, 'is_hybrid', False)
    
    if not (is_shs_dept or is_hybrid):
        return False
        
    if not gl_match(grade_level, teacher.grade_levels):
        if teacher.department != 'Both' and not is_hybrid:
            return False
            
    return True

def is_teacher_schedulable(teacher, active_teacher_user_ids):
    """
    Centralized eligibility rule for scheduling:
    A teacher is only schedulable if their Teacher record is active
    AND their associated User account is active.
    """
    if not getattr(teacher, 'is_active', True):
        return False
    if getattr(teacher, 'max_hours_per_day', 0) <= 0:
        return False
    return teacher.id in active_teacher_user_ids
