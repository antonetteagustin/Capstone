
# INSTRUMENTATION METRICS GLOBALS
mrv_total_calls = 0
mrv_ties_count = 0
mrv_tie_break_changes = 0

import collections
import copy

import datetime
import random
import os

GLOBAL_AUDIT_TRACE = []
def log_audit(event, phase, sec_id, sub_id, day, start, end, t_id, c_sch_len, d_res_len=None):
    GLOBAL_AUDIT_TRACE.append({
        'event': event, 'phase': phase, 'sec_id': sec_id, 'sub_id': sub_id, 
        'day': day, 'start': start, 'end': end, 't_id': t_id,
        'c_sch_len': c_sch_len, 'd_res_len': d_res_len
    })

import time
import random

from datetime import datetime
import uuid
from models import db, Teacher, Classroom, Section, Subject, Setting, Schedule, ScheduleRun

def time_to_min(t_str):
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def min_to_time(m):
    return f"{m//60:02d}:{m%60:02d}"

def get_expected_duration(department, base_duration_mins, day_of_week, settings_dict):
    """
    Shared source of truth for computing a subject's duration on a specific day.
    Accounts for regular days vs special mode overrides.
    """
    if not department:
        return base_duration_mins
        
    dept = department.lower()
    spec_enabled = settings_dict.get(f'{dept}_special_enabled') == 'yes'
    spec_days = settings_dict.get(f'{dept}_special_days', '').split(',')
    
    if spec_enabled and day_of_week in spec_days:
        special_dur = settings_dict.get(f'{dept}_special_duration')
        if special_dur and str(special_dur).strip():
            try:
                return int(special_dur)
            except ValueError:
                pass
    return base_duration_mins

class VirtualSubject:
    def __init__(self, sub, is_lab, freq):
        self.id = sub.id
        self.name = sub.name
        self.department = sub.department
        self.requires_lab = is_lab
        self.lab_room_id = getattr(sub, 'lab_room_id', None)
        self.duration_mins = sub.duration_mins
        self.meetings_per_week = freq
        self.grade_level = sub.grade_level
        self.tracks = getattr(sub, 'tracks', [])
        self.track = ','.join([t.name for t in getattr(sub, 'tracks', [])]) if getattr(sub, 'tracks', None) else getattr(sub, 'track', '')
        self.is_system = sub.is_system

def check_resource_availability(resource_id, day, time_str, resource_type='room', end_time_str=None, ignore_db=False):
    """
    Central conflict check function enforcing strict read-only access to existing schedules.
    Returns True if resource is available, False if conflicted. MUST NOT WRITE TO DB.
    """
    if ignore_db:
        return True
        
    from app import db, Schedule, ScheduleRun
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    if not active_run:
        return True
        
    s_min = time_to_min(time_str)
    e_min = time_to_min(end_time_str) if end_time_str else s_min + 5
    
    if resource_type == 'room':
        conflicts = Schedule.query.filter_by(run_id=active_run.id, room_id=resource_id, day_of_week=day).all()
    else:
        conflicts = Schedule.query.filter_by(run_id=active_run.id, teacher_id=resource_id, day_of_week=day).all()
        
    for c in conflicts:
        start_m = time_to_min(c.start_time)
        end_m = time_to_min(c.end_time)
        if max(s_min, start_m) < min(e_min, end_m):
            return False
            
    return True

def get_subject_priority(subject_name):
    """
    Returns the priority level of a subject.
    Priority 1 (High): Core subjects.
    Priority 2 (Flexible): Electives, TLE, Minor subjects.
    """
    core_keywords = ['math', 'english', 'science', 'filipino']
    name_lower = subject_name.lower()
    for kw in core_keywords:
        if kw in name_lower:
            return 1
    return 2

def validate_teacher_placement(t, day, cursor, dur, t_busy_day, check_db=True, ignore_db_state=False, soft_tolerances=None, diagnostics=None):
    """
    Centralized validation path for teacher placements.
    Evaluates overlaps, database hard locks, load utilization, and stay windows.
    Returns (is_valid, soft_penalty).
    """
    slots = set(range(cursor, cursor + dur, 5))
    if not slots.isdisjoint(t_busy_day):
        if diagnostics is not None: diagnostics['classification'] = "TEACHER FAILURE: Schedule Conflict"
        return False, 0
        
    if check_db and not check_resource_availability(t.id, day, min_to_time(cursor), 'teacher', min_to_time(cursor + dur), ignore_db=ignore_db_state):
        if diagnostics is not None: diagnostics['classification'] = "TEACHER FAILURE: Database DB Conflict (Hard Lock)"
        return False, 0

    load_ok = (len(t_busy_day) * 5 + dur) <= (t.max_hours_per_day)
    stay_ok = True
    f_s, l_e = cursor, cursor + dur
    if t_busy_day:
        f_s = min(t_busy_day)
        l_e = max(t_busy_day) + 5
        stay_ok = (max(l_e, cursor + dur) - min(f_s, cursor)) <= (t.stay_window_hours)
        
    if not (load_ok and stay_ok):
        if soft_tolerances:
            sw_grace = soft_tolerances.get('stay_window_grace_mins', 0)
            load_grace = soft_tolerances.get('load_grace_mins', 0)
            soft_load_ok = (len(t_busy_day) * 5 + dur) <= (t.max_hours_per_day + load_grace)
            soft_stay_ok = True
            if t_busy_day:
                soft_stay_ok = (max(l_e, cursor + dur) - min(f_s, cursor)) <= (t.stay_window_hours + sw_grace)
            if not (soft_load_ok and soft_stay_ok):
                if diagnostics is not None: 
                    diagnostics['classification'] = f"TEACHER FAILURE: Load utilization prevents placement. Load OK: {load_ok}, Stay OK: {stay_ok}"
                    diagnostics['teacher'] = getattr(t, 'name', 'Unknown')
                    diagnostics['required_duration'] = (len(t_busy_day) * 5 + dur) if not load_ok else (max(l_e, cursor + dur) - min(f_s, cursor))
                    diagnostics['remaining_shift_cap'] = t.max_hours_per_day if not load_ok else t.stay_window_hours
                return False, 0
            _soft_penalty = (0 if load_ok else 1) + (0 if stay_ok else 1)
            return True, _soft_penalty
        else:
            if diagnostics is not None: 
                diagnostics['classification'] = f"TEACHER FAILURE: Load utilization prevents placement. Load OK: {load_ok}, Stay OK: {stay_ok}"
                diagnostics['teacher'] = getattr(t, 'name', 'Unknown')
                diagnostics['required_duration'] = (len(t_busy_day) * 5 + dur) if not load_ok else (max(l_e, cursor + dur) - min(f_s, cursor))
                diagnostics['remaining_shift_cap'] = t.max_hours_per_day if not load_ok else t.stay_window_hours
            return False, 0
            
    return True, 0

    return True, 0


def repair_cross_shift_stay_windows(best_solution, target_sections, teachers, classrooms, settings):
    """
    Post-scheduling heuristic that attempts to optimize schedules to reduce
    stay windows of cross-shift teachers (assigned to both AM and PM sections).
    """
    if not best_solution:
        return
        
    from models import TLEBatch
    tle_batches = {b.id: b for b in TLEBatch.query.all()}
    
    # Pre-map sections and batches to their grade levels and shifts
    section_map = {s.id: s for s in target_sections}
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    
    def get_placement_grade_level(p):
        if p.get('section_id') is not None:
            sec = section_map.get(p['section_id'])
            if sec:
                return str(sec.grade_level)
        elif p.get('batch_id') is not None:
            batch = tle_batches.get(p['batch_id'])
            if batch:
                return str(batch.grade_level)
        return None

    def is_am_grade(gl):
        return gl in ['7', '8', 'Grade 7', 'Grade 8']
        
    def is_pm_grade(gl):
        return gl in ['9', '10', 'Grade 9', 'Grade 10']
        
    teachers_map = {t.id: t for t in teachers}
    
    # We run iteratively
    max_iterations = 5
    for iteration in range(max_iterations):
        improved_any = False
        
        # Build current busy maps
        t_busy = {}
        r_busy = {}
        sec_busy = {}
        for p in best_solution:
            tid = p.get('teacher_id')
            rid = p.get('room_id')
            sec_id = p.get('section_id')
            day = p['day']
            s_min = time_to_min(p['start'])
            e_min = time_to_min(p['end'])
            slots = set(range(s_min, e_min, 5))
            
            if tid:
                t_busy.setdefault(tid, {}).setdefault(day, set()).update(slots)
            if rid:
                r_busy.setdefault(rid, {}).setdefault(day, set()).update(slots)
            if sec_id:
                sec_busy.setdefault(sec_id, {}).setdefault(day, set()).update(slots)
                
        # Find JHS cross-shift stay window violations
        violations = []
        for tid, t in teachers_map.items():
            if t.name == "TBA": continue
            
            # Detect if this teacher has both AM and PM classes scheduled
            t_placements = [p for p in best_solution if p.get('teacher_id') == tid]
            if not t_placements: continue
            
            gls = {get_placement_grade_level(p) for p in t_placements}
            has_am = any(is_am_grade(g) for g in gls if g)
            has_pm = any(is_pm_grade(g) for g in gls if g)
            if not (has_am and has_pm):
                continue
                
            # Compute daily spans
            t_placements_by_day = {}
            for p in t_placements:
                t_placements_by_day.setdefault(p['day'], []).append(p)
                
            for day, day_pl in t_placements_by_day.items():
                starts = [time_to_min(p['start']) for p in day_pl]
                ends = [time_to_min(p['end']) for p in day_pl]
                span = max(ends) - min(starts)
                
                limit = t.stay_window_hours if t.stay_window_hours else 480
                grace = int(settings.get('stay_window_grace_mins', 30))
                max_allowed = limit + grace
                
                if span > max_allowed:
                    violations.append({
                        'teacher_id': tid,
                        'day': day,
                        'span': span,
                        'limit': limit,
                        'max_allowed': max_allowed,
                        'placements': day_pl
                    })
                    
        if not violations:
            break
            
        # Try to resolve/improve the worst violation first
        violations.sort(key=lambda x: x['span'] - x['max_allowed'], reverse=True)
        
        for viol in violations:
            tid = viol['teacher_id']
            day = viol['day']
            day_pl = viol['placements']
            
            # Sort placements on this day by start time
            day_pl = sorted(day_pl, key=lambda x: time_to_min(x['start']))
            p_earliest = day_pl[0]
            p_latest = day_pl[-1]
            
            # Try to relocate or swap p_earliest or p_latest to reduce span
            for p_target, target_type in [(p_earliest, 'earliest'), (p_latest, 'latest')]:
                if p_target.get('section_id') is None:
                    continue # Skip batch placements for direct relocation for now
                    
                sec_id = p_target['section_id']
                sec = section_map.get(sec_id)
                if not sec: continue
                
                cfg = get_section_day_config(sec, day)
                dur = time_to_min(p_target['end']) - time_to_min(p_target['start'])
                
                # Check possible starting timeslots for day D
                step = 5
                candidate_starts = list(range(cfg['start'], cfg['end'] - dur + 5, step))
                
                current_start = time_to_min(p_target['start'])
                if target_type == 'earliest':
                    candidate_starts = [st for st in candidate_starts if st > current_start]
                    candidate_starts.sort(reverse=True) # Prefer latest possible slots
                else:
                    candidate_starts = [st for st in candidate_starts if st < current_start]
                    candidate_starts.sort() # Prefer earliest possible slots
                    
                # Try relocation
                for new_start in candidate_starts:
                    new_end = new_start + dur
                    new_slots = set(range(new_start, new_end, 5))
                    
                    # Section check: section must be free during new_slots (excluding target's current slots)
                    sec_current_slots = set(range(time_to_min(p_target['start']), time_to_min(p_target['end']), 5))
                    sec_other_busy = sec_busy.get(sec_id, {}).get(day, set()) - sec_current_slots
                    if not new_slots.isdisjoint(sec_other_busy):
                        continue
                        
                    # Break checks for section
                    if any(not (new_end <= b_s or new_start >= b_e) for b_s, b_e in cfg['breaks'] + cfg.get('blocked_slots', [])):
                        continue
                        
                    # Room check: room must be free
                    rid = p_target.get('room_id')
                    if rid:
                        room_current_slots = set(range(time_to_min(p_target['start']), time_to_min(p_target['end']), 5))
                        room_other_busy = r_busy.get(rid, {}).get(day, set()) - room_current_slots
                        if not new_slots.isdisjoint(room_other_busy):
                            continue
                            
                    # Teacher check: teacher must be free (excluding target's current slots)
                    t_current_slots = set(range(time_to_min(p_target['start']), time_to_min(p_target['end']), 5))
                    t_other_busy = t_busy.get(tid, {}).get(day, set()) - t_current_slots
                    if not new_slots.isdisjoint(t_other_busy):
                        continue
                        
                    # Check stay window and workload limits for teacher with the new slot
                    t = teachers_map[tid]
                    temp_t_busy_day = set(t_other_busy) | new_slots
                    t_starts = [min(temp_t_busy_day)]
                    t_ends = [max(temp_t_busy_day)]
                    new_span = max(t_ends) - min(t_starts)
                    
                    if new_span >= viol['span']:
                        continue # Did not improve the span
                        
                    # Check validation rules
                    old_start, old_end = p_target['start'], p_target['end']
                    p_target['start'] = min_to_time(new_start)
                    p_target['end'] = min_to_time(new_end)
                    
                    # Validate
                    val_ok, _ = validate_teacher_placement(t, day, new_start, dur, temp_t_busy_day, soft_tolerances=settings)
                    if val_ok:
                        improved_any = True
                        break
                    else:
                        p_target['start'] = old_start
                        p_target['end'] = old_end
                        
                if improved_any:
                    break
                    
                # Try swap with another placement in the same section on day D
                sec_pl = [p for p in best_solution if p.get('section_id') == sec_id and p['day'] == day and p != p_target]
                for p_other in sec_pl:
                    dur_target = dur
                    dur_other = time_to_min(p_other['end']) - time_to_min(p_other['start'])
                    if dur_target != dur_other:
                        continue
                        
                    t_other_id = p_other.get('teacher_id')
                    if not t_other_id: continue
                    t_other = teachers_map[t_other_id]
                    
                    start_target_m = time_to_min(p_target['start'])
                    start_other_m = time_to_min(p_other['start'])
                    
                    if target_type == 'earliest' and start_other_m <= start_target_m:
                        continue
                    if target_type == 'latest' and start_other_m >= start_target_m:
                        continue
                        
                    t_target_current_slots = set(range(start_target_m, start_target_m + dur_target, 5))
                    t_other_current_slots = set(range(start_other_m, start_other_m + dur_other, 5))
                    
                    t_target_other_busy = t_busy.get(tid, {}).get(day, set()) - t_target_current_slots
                    t_other_other_busy = t_busy.get(t_other_id, {}).get(day, set()) - t_other_current_slots
                    
                    if not t_other_current_slots.isdisjoint(t_target_other_busy):
                        continue
                    if not t_target_current_slots.isdisjoint(t_other_other_busy):
                        continue
                        
                    r_target_id = p_target.get('room_id')
                    r_other_id = p_other.get('room_id')
                    if r_target_id != r_other_id:
                        if r_target_id:
                            r_target_other_busy = r_busy.get(r_target_id, {}).get(day, set()) - t_target_current_slots
                            if not t_other_current_slots.isdisjoint(r_target_other_busy):
                                continue
                        if r_other_id:
                            r_other_other_busy = r_busy.get(r_other_id, {}).get(day, set()) - t_other_current_slots
                            if not t_target_current_slots.isdisjoint(r_other_other_busy):
                                continue
                                
                    t = teachers_map[tid]
                    temp_t_target_busy = set(t_target_other_busy) | t_other_current_slots
                    temp_t_other_busy = set(t_other_other_busy) | t_target_current_slots
                    
                    new_span_target = max(temp_t_target_busy) - min(temp_t_target_busy)
                    if new_span_target >= viol['span']:
                        continue
                        
                    limit_other = t_other.stay_window_hours if t_other.stay_window_hours else 480
                    grace_other = int(settings.get('stay_window_grace_mins', 30))
                    max_allowed_other = limit_other + grace_other
                    new_span_other = max(temp_t_other_busy) - min(temp_t_other_busy)
                    if new_span_other > max_allowed_other:
                        continue
                        
                    val_target_ok, _ = validate_teacher_placement(t, day, start_other_m, dur_target, temp_t_target_busy, soft_tolerances=settings)
                    val_other_ok, _ = validate_teacher_placement(t_other, day, start_target_m, dur_other, temp_t_other_busy, soft_tolerances=settings)
                    
                    if val_target_ok and val_other_ok:
                        old_target_start, old_target_end = p_target['start'], p_target['end']
                        old_other_start, old_other_end = p_other['start'], p_other['end']
                        
                        p_target['start'] = old_other_start
                        p_target['end'] = old_other_end
                        p_other['start'] = old_target_start
                        p_other['end'] = old_target_end
                        
                        improved_any = True
                        break
                        
                if improved_any:
                    break
            if improved_any:
                break
                
        if not improved_any:
            break


ENABLE_LOCAL_REPAIR = False

def generate_schedule(progress_callback=None, force_continue=False, diagnostic_mode=False, phase='all', commit=True, enable_teacher_subject_priority=False, enable_reallocation_repair=False, shuffle_sections=False, ignore_db_state=False, stop_check=None, **kwargs):
    commit = kwargs.get('commit', True)
    mode = kwargs.get('mode', 'RUN')
    if [k for k in kwargs if k not in ['commit', 'mode']]:
        print(f"DEBUG: generate_schedule received unexpected kwargs: {kwargs}")
        import traceback
        traceback.print_stack()
        
    def update_progress(p, msg):
        if progress_callback:
            progress_callback(p, msg)
            
    def is_stopped():
        if stop_check and stop_check():
            return True
        return False

    if phase in ['jhs', 'all']:
        ignore_db_state = True

    start_time_proc = time.time()
    total_timeout = 600 # 10 minutes total limit
    update_progress(5, f"Initializing {phase.upper()} Data...")
    from app import get_missing_fields
    excluded_trace = []
    _logged_tq_diag = set()
    
    settings = {s.key: s.value for s in Setting.query.all()}
    
    def validate_schedules_preflight():
        active_r = ScheduleRun.query.filter_by(is_active=True).first()
        if active_r:
            all_sch = Schedule.query.filter_by(run_id=active_r.id).all()
        else:
            all_sch = Schedule.query.all()
        for s in all_sch:
            if s.section_id is None and s.batch_id is None:
                raise Exception(f"DATA INTEGRITY ERROR: Schedule {s.id} is an orphan (no section_id, no batch_id). Execution stopped.")
            if s.section_id is not None:
                if s.section is None:
                    raise Exception(f"DATA INTEGRITY ERROR: Schedule {s.id} has invalid section_id {s.section_id} (section not found).")
                if not s.section.department:
                    raise Exception(f"DATA INTEGRITY ERROR: Schedule {s.id} section {s.section.name} is missing a department.")
            if s.batch_id is not None:
                if s.batch is None:
                    raise Exception(f"DATA INTEGRITY ERROR: Schedule {s.id} has invalid batch_id {s.batch_id} (batch not found).")
    
    validate_schedules_preflight()
    
    teacher_target_limits = {}
    from models import TeacherAssignmentTarget
    try:
        for tgt in TeacherAssignmentTarget.query.all():
            teacher_target_limits[(tgt.teacher_id, tgt.subject_id)] = tgt.target_sections
    except Exception:
        pass
    
    def filter_incomplete(records, entity_type):
        valid = []
        for r in records:
            if r is None:
                raise Exception(f"DATA INTEGRITY ERROR: Encountered None object in {entity_type} collection.")
            if entity_type == 'Teacher' and getattr(r, 'name', '').lower() == 'tba': continue
            
            missing_str = get_missing_fields(r)
            if getattr(r, 'data_status', 'Complete') == 'Incomplete' or missing_str:
                name_val = getattr(r, 'name', f"ID {getattr(r, 'id', 'Unknown')}")
                req_list = ["* " + m.strip() for m in missing_str.split(",")] if missing_str else ["* Unspecified configuration"]
                reason_msg = "Status: Incomplete\nMissing Requirements:\n" + "\n".join(req_list) + "\n\nAction Taken:\nExcluded from scheduling until completed."
                excluded_trace.append({
                    'failure_type': 'Incomplete Configuration',
                    'classification_level': 'FAILURE',
                    'entity': name_val,
                    'entity_type': entity_type,
                    'reason': reason_msg,
                })
            else:
                valid.append(r)
        return valid

    teachers = filter_incomplete(Teacher.query.all(), 'Teacher')
    classrooms = filter_incomplete(Classroom.query.all(), 'Classroom')
    sections = filter_incomplete(Section.query.all(), 'Section')
    subjects = filter_incomplete(Subject.query.all(), 'Subject')
    days = settings.get('active_days', 'Monday,Tuesday,Wednesday,Thursday,Friday').split(',')
    
    # PHASE FILTERING: Determine which sections we are generating for
    print(f"DEBUG: Incoming section list before processing: {[getattr(s, 'name', '') for s in sections]}")
    if phase == 'jhs':
        target_sections = [s for s in sections if s.department == 'JHS']
    elif phase == 'shs':
        target_sections = [s for s in sections if s.department == 'SHS']
    else:
        target_sections = sections

    # === START: EMPTY QUEUE GUARD ===
    if not target_sections:
        import json as _json
        msg = "No eligible sections found for scheduling. Please ensure all sections have their required information completed."
        
        excluded_trace.append({
            'section': 'N/A', 'dept': 'N/A', 'grade': 'N/A', 'subject': 'N/A',
            'reason_code': 'VALIDATION_FAILED', 'reason_raw': msg, 'day': 'N/A'
        })
        
        diag = {
            "status": "VALIDATION_FAILED", 
            "failed_completeness": [], 
            "trace": excluded_trace,
            "phase": phase,
            "departments": ['JHS'] if phase == 'jhs' else (['SHS'] if phase == 'shs' else ['JHS', 'SHS']),
            "total_failures": 1,
            "breakdown": {"VALIDATION_FAILED": 1}
        }
        
        duration = round(time.time() - start_time_proc, 4)
        if commit:
            conflict_log_json = _json.dumps(diag)
            school_year = settings.get('school_year', 'S.Y. 2024-2025')
            
            if phase.upper() not in ['JHS', 'SHS']:
                raise ValueError(f"Architectural Rule Violation: ScheduleRun can only be committed with a specific department (JHS or SHS). Received phase: '{phase}'")
            
            ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).update({'is_active': False})
            target_run = ScheduleRun(
                duration=duration, conflicts=1, 
                conflict_log=conflict_log_json, is_active=True, school_year=school_year,
                department=phase.upper()
            )
            db.session.add(target_run)
            try:
                db.session.commit()
            except Exception as e:
                db.session.rollback()

        return False, duration, 1, "VALIDATION_FAILED", diag
    # === END: EMPTY QUEUE GUARD ===

    # removed ASSIGN ADVISER LATER VALIDATION

    # LOCK RULE: Unified cross-phase resource locking
    locked_cross_phase = []
    if not ignore_db_state and phase in ['jhs', 'shs']:
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if active_run:
            all_schedules = Schedule.query.filter_by(run_id=active_run.id).all()
            for s in all_schedules:
                if s.batch_id is None and s.section_id is None and s.room_id is None and s.teacher_id is None:
                    raise Exception(f"DATA INTEGRITY ERROR: Orphan schedule {s.id} detected during cross-phase locking.")
                
                # Exclude schedules of the CURRENT phase being generated
                if s.section is not None and s.section.department == phase.upper():
                    continue
                if s.batch_id is not None and phase.upper() == 'JHS':
                    continue
                
                # Include ANY schedule that belongs to active_run and has a room/teacher resource
                if s.room_id is not None or s.teacher_id is not None:
                    locked_cross_phase.append(s)

    tba_teacher = Teacher.query.filter_by(name="TBA").first()
    if not tba_teacher:
        tba_teacher = Teacher(name='TBA', is_active=True, max_hours_per_day=12, subjects='All', grade_levels='7,8,9,10,11,12')
        if commit:
            db.session.add(tba_teacher)
            db.session.commit()
    # Note: tba_teacher is NOT added to 'teachers' list to prevent silent fallback
    
    # Pre-calculate break slots
    sh_breaks = {
        'JHS_AM': (time_to_min(settings.get('jhs_am_break_start', '09:00')), time_to_min(settings.get('jhs_am_break_end', '09:30'))),
        'JHS_PM': (time_to_min(settings.get('jhs_pm_break_start', '15:00')), time_to_min(settings.get('jhs_pm_break_end', '15:30'))),
        'SHS_BREAK': (time_to_min(settings.get('shs_break_start', '09:30')), time_to_min(settings.get('shs_break_end', '10:00'))),
        'SHS_LUNCH': (time_to_min(settings.get('shs_lunch_start', '12:00')), time_to_min(settings.get('shs_lunch_end', '13:00'))),
        'JHS_AM_SPECIAL': (time_to_min(settings.get('jhs_am_special_break_start', '08:40')), time_to_min(settings.get('jhs_am_special_break_end', '09:10'))),
        'JHS_PM_SPECIAL': (time_to_min(settings.get('jhs_pm_special_break_start', '14:40')), time_to_min(settings.get('jhs_pm_special_break_end', '15:10'))),
        'SHS_SPECIAL': (time_to_min(settings.get('shs_special_break_start', '09:30')), time_to_min(settings.get('shs_special_break_end', '10:00'))),
        'SHS_SPECIAL_LUNCH': (time_to_min(settings.get('shs_special_lunch_start', '12:00')), time_to_min(settings.get('shs_special_lunch_end', '13:00')))
    }

    def get_section_shift(dept, grade_level):
        if dept == 'SHS': return 'FULL_DAY'
        gl = str(grade_level).upper().replace('GRADE', '').strip()
        is_am = settings.get(f'jhs_am_grade_{gl}') in ['active', 'on']
        is_pm = settings.get(f'jhs_pm_grade_{gl}') in ['active', 'on']
        if is_am and is_pm: return 'FULL_DAY'
        elif is_pm and not is_am: return 'PM'
        else: return 'AM'

    # Pre-allocate dynamic home rooms based on strict shift validation
    room_shift_owners = {r.id: set() for r in classrooms}
    
    # 1. Register static room owners
    for s in sections:
        if s is None: continue
        if s.room_id and s.room_id in room_shift_owners:
            room_shift_owners[s.room_id].add(get_section_shift(s.department, s.grade_level))
            
    # 2. Assign fallback rooms to target sections missing a room
    for sec in target_sections:
        if sec is None: continue
        if not sec.room_id:
            sec_shift = get_section_shift(sec.department, sec.grade_level)
            for r in classrooms:
                if r is None: continue
                if r.room_type == 'Room' and r.building in [sec.department, 'Both']:
                    owners = room_shift_owners[r.id]
                    if sec_shift == 'FULL_DAY' or 'FULL_DAY' in owners: continue
                    if sec_shift in owners: continue
                    # Room is available for this shift
                    sec.room_id = r.id
                    owners.add(sec_shift)
                    break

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
        
        # Flex match: check if req is part of any target (e.g. '11' matches '11STEM')
        for t in targets:
            if req == t or (len(req) >= 1 and req in t):
                return True
        return False

    def normalize_track(track_val):
        if not track_val: return []
        import re
        val = str(track_val).upper().replace('[', '').replace(']', '').replace('"', '').replace("'", "")
        val = re.sub(r'[,;/]', ',', val)
        val = re.sub(r'\bTVL\s*[-_]?\s*ICT\b', 'TVL-ICT', val)
        return [t.strip() for t in val.split(',') if t.strip()]

    def track_match(req_track, target_track_str):
        targets = normalize_track(target_track_str)
        if not targets or "N/A" in targets or "ALL" in targets or "NONE" in targets: return True
        reqs = normalize_track(req_track)
        if not reqs: return False
        for r in reqs:
            if r in targets: return True
        return False
        for r in reqs:
            if r in targets: return True
        return False

    def get_section_day_config(sec, day):
        # Check for Special Mode (e.g. Friday tweaks)
        dept = sec.department
        spec_enabled = settings.get(f'{dept.lower()}_special_enabled') == 'yes'
        spec_days = settings.get(f'{dept.lower()}_special_days', '').split(',')
        is_special_day = spec_enabled and day in spec_days
        
        if sec.name and sec.name.strip() in ['J34', 'J35', 'J26']:
            print(f"DEBUG: After eligibility filtering for section '{sec.name}' on {day}: is_special_day={is_special_day}, spec_enabled={spec_enabled}, spec_days={spec_days}")
        
        gl_clean = str(sec.grade_level).upper().replace('GRADE', '').strip()
        
        g_break = None
        if not is_special_day:
            b_s = settings.get(f'grade_{gl_clean}_break_start')
            b_e = settings.get(f'grade_{gl_clean}_break_end')
            if b_s and b_e:
                g_break = (time_to_min(b_s), time_to_min(b_e))
        else:
            b_s = settings.get(f'grade_{gl_clean}_special_break_start')
            b_e = settings.get(f'grade_{gl_clean}_special_break_end')
            if b_s and b_e:
                g_break = (time_to_min(b_s), time_to_min(b_e))

        # Base shift config
        if sec.department == 'SHS':
            s_start = time_to_min(settings.get('shs_special_start' if is_special_day else 'shs_start', '07:30' if is_special_day else '07:00'))
            s_end = time_to_min(settings.get('shs_special_end' if is_special_day else 'shs_end', '15:30' if is_special_day else '17:00'))
            if is_special_day:
                breaks = [g_break if g_break else sh_breaks['SHS_SPECIAL'], sh_breaks['SHS_SPECIAL_LUNCH']]
            else:
                breaks = [g_break if g_break else sh_breaks['SHS_BREAK'], sh_breaks['SHS_LUNCH']]
        else:
            # Consistent JHS shift detection: default to AM unless PM-only is confirmed
            is_am_sec = settings.get(f'jhs_am_grade_{gl_clean}') in ['active', 'on']
            is_pm_sec = settings.get(f'jhs_pm_grade_{gl_clean}') in ['active', 'on']
            
            if is_pm_sec and not is_am_sec:
                s_start = time_to_min(settings.get('jhs_special_pm_start' if is_special_day else 'jhs_pm_start', '11:55' if is_special_day else '12:00'))
                s_end = time_to_min(settings.get('jhs_special_pm_end' if is_special_day else 'jhs_pm_end', '16:50' if is_special_day else '18:00'))
                breaks = [g_break if g_break else sh_breaks['JHS_PM_SPECIAL'] if is_special_day else (g_break if g_break else sh_breaks['JHS_PM'])]
            else:
                s_start = time_to_min(settings.get('jhs_special_am_start' if is_special_day else 'jhs_am_start', '07:00' if is_special_day else '06:00'))
                s_end = time_to_min(settings.get('jhs_special_am_end' if is_special_day else 'jhs_am_end', '11:55' if is_special_day else '12:00'))
                breaks = [g_break if g_break else sh_breaks['JHS_AM_SPECIAL'] if is_special_day else (g_break if g_break else sh_breaks['JHS_AM'])]
        
        spec_dur = get_expected_duration(dept, None, day, settings) if is_special_day else None
        extra_sub = settings.get(f'{dept.lower()}_special_extra_subject', '').strip() if spec_enabled else None
        
        blocked_slots = []
        if sec.id in sec_tle_mapping:
            b_id = sec_tle_mapping[sec.id]['batch_id']
            if b_id in batch_placements_by_day and day in batch_placements_by_day[b_id]:
                blocked_slots.append(batch_placements_by_day[b_id][day])
                
        # Apply Free Period configuration rules as true hard vacancies
        fp_placement = settings.get(f'{dept.lower()}_free_period_{day}_placement', 'none')
        try:
            fp_count = int(settings.get(f'{dept.lower()}_free_period_{day}_count', '0'))
        except ValueError:
            fp_count = 0
        
        if fp_placement != 'none' and fp_count > 0:
            period_len = 60 if dept == 'SHS' else 50
            total_fp_mins = fp_count * period_len
            if fp_placement == 'last':
                blocked_slots.append((s_end - total_fp_mins, s_end))
            elif fp_placement == 'first':
                blocked_slots.append((s_start, s_start + total_fp_mins))
                
        cfg = {'start': s_start, 'end': s_end, 'breaks': breaks, 'blocked_slots': blocked_slots, 'is_special': is_special_day, 'spec_dur': spec_dur, 'extra_sub': extra_sub}
        if sec.name == 'J33' and day == 'Friday':
            with open('trace_pm_config.txt', 'a') as f:
                f.write(f"J33 Friday Config: start={s_start}, end={s_end}, breaks={breaks}\n")
        return cfg

    import json
    import os
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'curriculum_config.json')
    try:
        with open(config_path, 'r') as f:
            curriculum_config = json.load(f)
        sem1_ids = set(curriculum_config.get("SHS", {}).get("SEM1", []))
        sem2_ids = set(curriculum_config.get("SHS", {}).get("SEM2", []))
    except Exception as e:
        sem1_ids = set()
        sem2_ids = set()
    
    active_semester = settings.get("active_semester", "SEM1")
    
    def check_subject_semester(sub, active_sem):
        if sub.department != 'SHS': 
            return True, None
            
        # Bypass Special/Extra subjects (like Homeroom) that might not be formally mapped
        if getattr(sub, 'meetings_per_week', 1) == 0:
            return True, None
            
        # If subject is explicitly mapped to a semester, allow it regardless of active semester
        # Semester logic is deferred to the scheduling prioritization layer
        if sub.id in sem1_ids or sub.id in sem2_ids:
            return True, None
            
        # If subject is NOT mapped to any semester, issue a warning but allow it to pass
        # This prevents valid newly imported subjects from being silently excluded based purely on ID
        return True, f"UNMAPPED_SHS_SUBJECT: Subject '{sub.name}' (ID: {sub.id}) is not defined in curriculum_config.json."

    def get_section_slot_starts(sec, d, dur_mins=60):
        cfg = get_section_day_config(sec, d)
        starts = []
        c_start = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
        c_end = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
        breaks = []
        for b in cfg.get('breaks', []):
            b_s = time_to_min(b[0]) if isinstance(b[0], str) else b[0]
            b_e = time_to_min(b[1]) if isinstance(b[1], str) else b[1]
            breaks.append((b_s, b_e))
        for b in cfg.get('blocked_slots', []):
            b_s = time_to_min(b[0]) if isinstance(b[0], str) else b[0]
            b_e = time_to_min(b[1]) if isinstance(b[1], str) else b[1]
            breaks.append((b_s, b_e))
        
        curr = c_start
        while curr + dur_mins <= c_end:
            in_break = False
            for b_s, b_e in breaks:
                if b_s <= curr < b_e:
                    curr = b_e
                    in_break = True
                    break
            if in_break:
                continue
            overlaps_break = any(not (curr + dur_mins <= b_s or curr >= b_e) for b_s, b_e in breaks)
            if overlaps_break:
                curr += 5
                continue
            starts.append(curr)
            curr += 5
        return starts

    # Prepare Section-Subject Requirements
    # TLE Pre-scan: Determine constraints and deterministic specialization
    from models import TLEBatch
    tle_batches = TLEBatch.query.all()
    
    # 1. Establish deterministic section-to-specialization mapping
    sec_tle_mapping = {}
    for batch in tle_batches:
        b_secs = sorted([bs.section for bs in batch.sections if bs.section in target_sections], key=lambda x: x.name)
        tle_subs = sorted([s for s in subjects if getattr(s, 'is_tle_specialization', False) and gl_match(batch.grade_level, s.grade_level)], key=lambda x: x.name)
        if not tle_subs or not b_secs: continue
        for i, sec in enumerate(b_secs):
            assigned_sub = tle_subs[i % len(tle_subs)]
            sec_tle_mapping[sec.id] = {'batch_id': batch.id, 'assigned_sub_id': assigned_sub.id}
            
    # PRE-COMPUTE TLE TEACHERS
    tle_sub_to_teachers = {}
    for t in teachers:
        if not t.is_active: continue
        for s_name in (t.subjects or '').split(','):
            s_name = s_name.strip()
            if s_name:
                for sub in subjects:
                    if sub.name.strip() == s_name:
                        tle_sub_to_teachers.setdefault(sub.id, []).append(t)

    # 2. Establish batch-level time-slot locking constraints & Placements
    def _earliest_valid_slot(from_cursor, dur, shift_end, breaks, locked_start=None):
        if locked_start is not None:
            if locked_start < from_cursor or locked_start + dur > shift_end: return None
            if any(not (locked_start + dur <= b_s or locked_start >= b_e) for b_s, b_e in breaks): return None
            return locked_start
        cur = from_cursor
        while cur + dur <= shift_end:
            skipped = False
            for b_s, b_e in breaks:
                if b_s <= cur < b_e:
                    cur = b_e
                    skipped = True
                    break
            if skipped:
                continue
            if any(not (cur + dur <= b_s or cur >= b_e) for b_s, b_e in breaks):
                cur += 5
                continue
            return cur
        return None

    def _latest_valid_slot(dur, shift_start, to_cursor, breaks):
        cur = to_cursor - dur
        while cur >= shift_start:
            skipped = False
            for b_s, b_e in breaks:
                if b_s < cur + dur <= b_e:
                    cur = b_s - dur
                    skipped = True
                    break
                elif b_s <= cur < b_e:
                    cur = b_s - dur
                    skipped = True
                    break
            if skipped:
                continue
            if any(not (cur + dur <= b_s or cur >= b_e) for b_s, b_e in breaks):
                cur -= 5
                continue
            return cur
        return None

    import random
    batch_time_locks = {}
    global_batch_placements = []
    batch_placements_by_day = {}
    
    # Track used resources globally to prevent cross-batch collisions
    used_teachers = {} # (day, time) -> set(teacher_id)
    used_rooms = {}    # (day, time) -> set(room_id)
    tle_t_global_mins = {t.id: 0 for t in teachers}
    tle_t_daily_mins = {t.id: {d: 0 for d in days} for t in teachers}

    # Stably sort batches by ID for deterministic diversification/rotation
    stable_batches = sorted(list(tle_batches), key=lambda x: x.id)
    batch_indices = {b.id: idx for idx, b in enumerate(stable_batches)}

    shuffled_batches = list(tle_batches)
    random.shuffle(shuffled_batches)

    for batch in shuffled_batches:
        b_secs = [bs.section for bs in batch.sections if bs.section in target_sections]
        tle_subs = [s for s in subjects if getattr(s, 'is_tle_specialization', False) and gl_match(batch.grade_level, s.grade_level)]
        if not b_secs or not tle_subs: continue
        
        dur = max(getattr(s, 'duration_mins', 60) for s in tle_subs)
        freq = max(getattr(s, 'meetings_per_week', 4) for s in tle_subs)
        
        placed_blocks = 0
        batch_locks = {}
        
        b_idx = batch_indices[batch.id]
        import itertools
        
        if freq > len(days): continue
        
        # Generate candidate day combinations for flexible weekdays
        day_combinations = list(itertools.combinations(days, freq))
        if not day_combinations: continue
        
        # Use the first active day to build the template slots (since same time of day is enforced)
        template_d = days[0]
        cfg = get_section_day_config(b_secs[0], template_d)
        dur_eff = cfg['spec_dur'] if cfg['is_special'] and cfg['spec_dur'] else dur
        
        # Reconstruct the exact admin-defined timetable grid slots for this shift
        slot_starts = []
        curr = cfg['start']
        
        if cfg['is_special'] and cfg['extra_sub']:
            extra_dur = cfg['spec_dur']
            pos = settings.get(f'{b_secs[0].department.lower()}_special_position', 'first')
            if pos == 'first':
                pin_start = _earliest_valid_slot(curr, extra_dur, cfg['end'], cfg['breaks'])
                if pin_start is not None:
                    curr = pin_start + extra_dur
                cfg_end_eff = cfg['end']
            else:
                pin_start = _latest_valid_slot(extra_dur, cfg['start'], cfg['end'], cfg['breaks'])
                if pin_start is not None:
                    cfg_end_eff = pin_start
                else:
                    cfg_end_eff = cfg['end']
        else:
            cfg_end_eff = cfg['end']
            
        while curr + dur_eff <= cfg_end_eff:
            in_break = False
            for b_s, b_e in cfg['breaks']:
                if b_s <= curr < b_e:
                    curr = b_e
                    in_break = True
                    break
            if in_break:
                continue
            
            overlaps_break = any(not (curr + dur_eff <= b_s or curr >= b_e) for b_s, b_e in cfg['breaks'])
            if overlaps_break:
                curr += 5
                continue
            
            slot_starts.append(curr)
            curr += dur_eff
            
        if not slot_starts:
            continue
            
        # Deterministically rotate/offset slot starts per batch and day to prevent clustering
        d_idx = days.index(template_d)
        offset = (b_idx + d_idx) % len(slot_starts)
        rotated_slots = slot_starts[offset:] + slot_starts[:offset]
        
        batch_scheduled = False
        
        for start_m in rotated_slots:
            end_m = start_m + dur_eff
            
            for target_days in day_combinations:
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
                    break
            
            if batch_scheduled:
                break
                
        if batch_scheduled:
            batch_time_locks[batch.id] = batch_locks

    for p in global_batch_placements:
        b_id = p['batch_id']
        d = p['day']
        if b_id not in batch_placements_by_day:
            batch_placements_by_day[b_id] = {}
        s_m = time_to_min(p['start'])
        e_m = time_to_min(p['end'])
        batch_placements_by_day[b_id][d] = (s_m, e_m)

    sections_requirements = {}
    for sec in target_sections:
        if sec is None: continue
        
        if sec.name and sec.name.strip() in ['J34', 'J35', 'J26']:
            print(f"DEBUG: After normalization: Section '{sec.name}' -> repr: {repr(sec.name)}")
            
        reqs = []
        dept = sec.department
        spec_extra_name = settings.get(f'{dept.lower()}_special_extra_subject', '').strip()
        
        for sub in subjects:
            if sub is None: continue
            if sub.department == dept:
                # 0. SEMESTER SCOPE FILTER
                is_valid, err_msg = check_subject_semester(sub, active_semester)
                if err_msg:
                    if "UNMAPPED_SHS_SUBJECT" in err_msg:
                        if progress_callback:
                            progress_callback(10, f"WARNING: {err_msg}")
                    else:
                        raise RuntimeError(err_msg)
                if not is_valid:
                    continue
                    
                # Normal match
                if gl_match(sec.grade_level, sub.grade_level):
                    sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
                    sub_track_str = ','.join([t.name for t in getattr(sub, 'tracks', [])]) if getattr(sub, 'tracks', None) else ''
                    if dept != 'SHS' or track_match(sec_track_str, sub_track_str):
                        # Apply TLE Specialization Filter
                        if getattr(sub, 'is_tle_specialization', False):
                            continue # TLE specializations are now scheduled globally per batch
                            
                        # Filter out the "Extra" subject from regular pool if it exists
                        if sub.name.strip() != spec_extra_name:
                            if getattr(sub, 'requires_lab', False):
                                lec_count = getattr(sub, 'lecture_sessions', 0)
                                lab_count = getattr(sub, 'lab_sessions', 0)
                                if lec_count > 0:
                                    v = VirtualSubject(sub, False, lec_count)
                                    if getattr(sub, 'is_tle_specialization', False): v.locked_batch_id = sec_tle_mapping[sec.id]['batch_id']
                                    reqs.append(v)
                                if lab_count > 0:
                                    v = VirtualSubject(sub, True, lab_count)
                                    if getattr(sub, 'is_tle_specialization', False): v.locked_batch_id = sec_tle_mapping[sec.id]['batch_id']
                                    reqs.append(v)
                                # Fallback if data hasn't been migrated correctly
                                if lec_count == 0 and lab_count == 0 and sub.meetings_per_week > 0:
                                    v = VirtualSubject(sub, True, sub.meetings_per_week)
                                    if getattr(sub, 'is_tle_specialization', False): v.locked_batch_id = sec_tle_mapping[sec.id]['batch_id']
                                    reqs.append(v)
                            else:
                                if getattr(sub, 'is_tle_specialization', False):
                                    v = VirtualSubject(sub, False, sub.meetings_per_week)
                                    v.locked_batch_id = sec_tle_mapping[sec.id]['batch_id']
                                    reqs.append(v)
                                else:
                                    reqs.append(sub)
        
        # Add the Extra subject separately so we can handle its unique placement
        sections_requirements[sec.id] = reqs
        
    # --- VIRTUAL SUBJECT PROVISIONING ---
    # Ensure Special subjects (from settings) exist in DB so they have IDs
    # Since we added is_system, we can hide them from UI later
    for dept_code in ['jhs', 'shs']:
        sp_enabled = settings.get(f'{dept_code}_special_enabled') == 'yes'
        sp_name = settings.get(f'{dept_code}_special_extra_subject', '').strip()
        if sp_enabled and sp_name:
            existing = Subject.query.filter_by(name=sp_name, department=dept_code.upper()).first()
            if not existing:
                new_sub = Subject(
                    name=sp_name, 
                    department=dept_code.upper(), 
                    duration_mins=int(settings.get(f'{dept_code}_special_duration', '40')),
                    meetings_per_week=0, # Special only
                    is_system=True
                )
                if commit:
                    db.session.add(new_sub)
                    db.session.commit()
                if new_sub is not None and new_sub not in subjects:
                    subjects.append(new_sub) # Add to our local list
            elif existing is not None and existing not in subjects:
                subjects.append(existing)

    best_solution = None
    best_failed_count = 999
    best_details = []

    # --- FORWARD CHECKING HELPER ---
    # Determines the earliest valid time slot a subject can start at or after `from_cursor`,
    # considering break gaps. Returns None if no valid window exists before shift end.
    def _earliest_valid_slot(from_cursor, dur, shift_end, breaks, locked_start=None):
        if locked_start is not None:
            if locked_start < from_cursor or locked_start + dur > shift_end: return None
            if any(not (locked_start + dur <= b_s or locked_start >= b_e) for b_s, b_e in breaks): return None
            return locked_start
            
        cur = from_cursor
        while cur + dur <= shift_end:
            # Advance past any break that contains `cur`
            skipped = False
            for b_s, b_e in breaks:
                if b_s <= cur < b_e:
                    cur = b_e
                    skipped = True
                    break
            if skipped:
                continue
            # Ensure the entire [cur, cur+dur) window doesn't cross into a break
            if any(not (cur + dur <= b_s or cur >= b_e) for b_s, b_e in breaks):
                cur += 5
                continue
            return cur  # Valid slot found
        return None  # No valid slot within shift

    # Determines the latest valid time slot a subject can start at ending before or at `to_cursor`.
    def _latest_valid_slot(dur, shift_start, to_cursor, breaks):
        cur = to_cursor - dur
        while cur >= shift_start:
            skipped = False
            for b_s, b_e in breaks:
                if b_s < cur + dur <= b_e:
                    cur = b_s - dur
                    skipped = True
                    break
                elif b_s <= cur < b_e:
                    cur = b_s - dur
                    skipped = True
                    break
            if skipped:
                continue
            # Ensure the entire [cur, cur+dur) window doesn't cross into a break
            if any(not (cur + dur <= b_s or cur >= b_e) for b_s, b_e in breaks):
                cur -= 5
                continue
            return cur
        return None

    PATTERN_BONUS_WEIGHT = -150  # Bonus applied to MRV score to preserve established daily patterns

    # FORWARD CHECK: After tentatively assigning a slot, verify that every remaining
    # subject still has at least one eligible teacher with a free slot in the remaining
    # shift window. If any remaining subject is already doomed, prune this branch.
    def _forward_check(remaining_subs, day, after_cursor, t_busy, r_busy, sub_to_teachers, cfg, sec, diagnostics=None):
        next_cursor = after_cursor
        # Walk through remaining subjects in their priority order and check viability
        for rs in remaining_subs:
            rs_dur = cfg['spec_dur'] if cfg['is_special'] else rs.duration_mins
            b_id = getattr(rs, 'locked_batch_id', None)
            l_start = batch_time_locks[b_id].get(day) if b_id and b_id in batch_time_locks else None
            # Find the earliest window this remaining subject could occupy
            earliest = _earliest_valid_slot(next_cursor, rs_dur, cfg['end'], cfg['breaks'] + cfg.get('blocked_slots', []), l_start)
            if earliest is None:
                if diagnostics is not None: diagnostics['classification'] = "Forward check pruning (Shift exhausted)"
                return False  # Shift window exhausted — branch is doomed
            
            # Check if any eligible teacher is free at any point from next_cursor onward
            rs_teachers = [t for t in sub_to_teachers.get(rs.id, []) if t is not None]  # Guard: filter None entries
            if not rs_teachers:
                if diagnostics is not None: diagnostics['classification'] = "Forward check pruning (No eligible teachers)"
                return False  # No teachers at all — always doomed
            
            has_viable_teacher = False
            for t in rs_teachers:
                if t.id not in t_busy: continue  # Guard: teacher not in current phase's busy map
                # Quick check: teacher must not be fully booked for this day
                teacher_used_mins = len(t_busy[t.id][day]) * 5
                if teacher_used_mins + rs_dur > t.max_hours_per_day:
                    continue  # Over daily load limit
                # Check if teacher has any free 5-min granule from earliest onward
                scan = earliest
                while scan + rs_dur <= cfg['end']:
                    candidate_slots = set(range(scan, scan + rs_dur, 5))
                    if candidate_slots.isdisjoint(t_busy[t.id][day]):
                        has_viable_teacher = True
                        break
                    if l_start is not None: break
                    scan += 5
                if has_viable_teacher:
                    break
            
            if not has_viable_teacher:
                if diagnostics is not None: diagnostics['classification'] = "Forward check pruning (Teachers busy)"
                return False  # No teacher can serve this remaining subject — prune
        
        return True  # All remaining subjects still have viable assignments

    # --- Backtracking Logic ---
    def solve_day_sequence(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, soft_tolerances=None, best_partial=None, current_path=None, teacher_global_demand=None, pattern_history=None):

        if getattr(sec, 'name', '') == 'S8':
            if day == 'Thursday':
                with open('s8_log.txt', 'a') as lf:
                    lf.write(f"\n--- {getattr(sec, 'name', '')} {day} --- Cursor: {cursor} Depth: {len(current_path) if current_path else 0}\n")
                    lf.write(f"Remaining subs: {[getattr(s, 'name', '') for s in remaining_subs]}\n")
                    for s in remaining_subs:
                        t_list = sub_to_teachers.get(s.id, [])
                        t = t_list[0] if t_list else None
                        if t:
                            busy = sorted(list(t_busy[t.id][day]))
                            if busy: lf.write(f"  {t.name} (for {s.name}): busy count {len(busy)} {busy[:5]}...\n")

        """soft_tolerances: optional dict with keys:
           'stay_window_grace_mins'  - extra minutes beyond t.stay_window_hours allowed (soft)
           'load_grace_mins'         - extra minutes beyond t.max_hours_per_day allowed (soft)
           When None, behaviour is identical to the hard-constraint-only version.
        """
        if best_partial is None:
            best_partial = {'path': [], 'diagnostics': {}}
        if current_path is None:
            current_path = []
        if is_stopped(): return None
        
        # BASE CASE: All subjects assigned
        if not remaining_subs:
            if len(current_path) > len(best_partial['path']):
                best_partial['path'] = list(current_path)
                best_partial['diagnostics'] = dict(diagnostics) if diagnostics else {}
            return []

        # PERFORMANCE LOCK: 15s limit per section-day
        if time.time() - start_time > 15:
            if diagnostics is not None:
                diagnostics['classification'] = "Timeout / Too many constraint combinations"
            if len(current_path) > len(best_partial['path']):
                best_partial['path'] = list(current_path)
                best_partial['diagnostics'] = dict(diagnostics) if diagnostics else {}
            return None
        
        # --- HARD BREAK ENFORCEMENT ---
        # If cursor is inside a break, jump to the end of the break
        # Use a loop to handle potential back-to-back breaks
        jumped = True
        while jumped:
            jumped = False
            for b_start, b_end in cfg['breaks'] + cfg.get('blocked_slots', []):
                if b_start <= cursor < b_end:
                    cursor = b_end
                    jumped = True
                    break

        # 1. FEASIBILITY & PRUNING
        total_dur = sum(cfg['spec_dur'] if cfg['is_special'] else s.duration_mins for s in remaining_subs)
        if cursor + total_dur > cfg['end']:
            if diagnostics is not None:
                diagnostics['classification'] = "Overloaded student schedules / Unavailable time slots"
                diagnostics['remaining_shift_cap'] = cfg['end'] - cursor
                diagnostics['required_duration'] = total_dur
            if len(current_path) > len(best_partial['path']):
                best_partial['path'] = list(current_path)
                best_partial['diagnostics'] = dict(diagnostics) if diagnostics else {}
            return None

        # --- SUBJECT REORDERING: Weighted Composite MRV (LPT-Structural Hybrid) ---
        # Priority model:
        #   structural_bonus  — small constant boost for core/structural subjects (-50)
        #   duration_weight   — strong LPT factor: long blocks placed early (-2 * dur)
        #   domain_weight     — retained from MRV, but no longer dominant (+5 * domain)
        # TLE is additionally fragmentation-sensitive: its structural bonus is only
        # applied when a clean contiguous block of its full duration still fits at cursor.
        STRUCTURAL_SUBJECTS = {
            'MATH', 'MATHEMATICS', 'ENGLISH', 'SCIENCE', 'FILIPINO', 'TLE', 'MAPEH',
            'VALUES EDUCATION', 'ESP', 'EDUKASYON SA PAGPAPAKATAO', 'VE',
            'ARALING PANLIPUNAN', 'AP'
        }

        def _live_domain_size(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            b_id = getattr(s, 'locked_batch_id', None)
            l_start = batch_time_locks[b_id].get(day) if b_id and b_id in batch_time_locks else None
            
            if _earliest_valid_slot(cursor, s_dur, cfg['end'], cfg['breaks'] + cfg.get('blocked_slots', []), l_start) is None:
                return 0  # Doomed regardless of teachers

            viable = 0
            for t in sub_to_teachers.get(s.id, []):
                if t is None: continue
                used_mins = len(t_busy[t.id][day]) * 5
                if used_mins + s_dur > t.max_hours_per_day:
                    continue
                scan = cursor
                if l_start is not None: scan = l_start
                while scan + s_dur <= cfg['end']:
                    candidate = set(range(scan, scan + s_dur, 5))
                    if candidate.isdisjoint(t_busy[t.id][day]):
                        viable += 1
                        break
                    if l_start is not None: break
                    scan += 5
            return viable

        _clean_block_cache = {}
        def _has_clean_block(s):
            """True if a fully contiguous, break-free slot of s.duration_mins
            still exists at or after the current cursor — used for TLE fragmentation guard."""
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            
            if len(target_sections) > 60 and s_dur in _clean_block_cache:
                return _clean_block_cache[s_dur]
                
            scan = cursor
            while scan + s_dur <= cfg['end']:
                in_break = any(b_s <= scan < b_e or b_s < scan + s_dur <= b_e
                               for b_s, b_e in cfg['breaks'] + cfg.get('blocked_slots', []))
                if not in_break:
                    if len(target_sections) > 60: _clean_block_cache[s_dur] = True
                    return True
                scan += 5
            
            if len(target_sections) > 60: _clean_block_cache[s_dur] = False
            return False

        def _mrv_sort_key(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            domain = _live_domain_size(s)
            s_name = s.name.upper()
            is_structural = s_name in STRUCTURAL_SUBJECTS

            # TLE: structural bonus only when a clean block still exists (fragmentation-sensitive)
            if s_name == 'TLE':
                structural_bonus = -50 if _has_clean_block(s) else 0
            else:
                structural_bonus = -50 if is_structural else 0

            duration_weight = -2 * s_dur          # strong: long blocks placed first
            domain_weight   =  5 * domain         # retained: scarcer teachers still matter

            pattern_bonus = 0
            if pattern_history and s.id in pattern_history:
                cfg_start = cfg['start'] if isinstance(cfg['start'], int) else time_to_min(cfg['start'])
                current_offset = cursor - cfg_start
                if current_offset in pattern_history[s.id]:
                    pattern_bonus = PATTERN_BONUS_WEIGHT

            base_val = structural_bonus + duration_weight + domain_weight + pattern_bonus
            t_id = phase1_allocation.get((sec.id, s.id))
            is_cross = t_id in cross_shift_teachers_set if 'cross_shift_teachers_set' in globals() or 'cross_shift_teachers_set' in locals() else False
            tie_break = -1 if is_cross else 0
            return (base_val, tie_break)

        # Instrumented sort comparison for tie-break experiment
        global mrv_total_calls, mrv_ties_count, mrv_tie_break_changes
        mrv_total_calls += 1
        
        # Sort baseline (just by base_val)
        sorted_baseline = sorted(remaining_subs, key=lambda s: _mrv_sort_key(s)[0])
        # Sort with tie-break
        sorted_tiebreak = sorted(remaining_subs, key=_mrv_sort_key)
        
        # Check if there are ties in baseline keys
        base_keys = [_mrv_sort_key(s)[0] for s in remaining_subs]
        if len(base_keys) != len(set(base_keys)):
            mrv_ties_count += 1
            if [s.id for s in sorted_baseline] != [s.id for s in sorted_tiebreak]:
                mrv_tie_break_changes += 1
                
        sorted_subs = sorted_tiebreak
        idx_list = [remaining_subs.index(s) for s in sorted_subs]

        # 2. ATTEMPT PLACEMENT AT CURRENT CURSOR
        for i in idx_list:
            sub = remaining_subs[i]
            
            # Enforce batch time-slot locks
            b_id = getattr(sub, 'locked_batch_id', None)
            if b_id and b_id in batch_time_locks:
                l_start = batch_time_locks[b_id].get(day)
                if l_start is None:
                    if diagnostics is not None and not diagnostics.get('classification'):
                        diagnostics['classification'] = "Batch Lock Mismatch: Subject distributed to non-locked day"
                    return None
                if cursor != l_start:
                    continue

            if sec.name == 'J34' and 'Values' in sub.name and day == 'Friday':
                for t_name in ['SixtyTwo', 'SixtyThree', 'SixtyFour']:
                    t_id = next((t.id for t in teachers if t.name == t_name), None)
                    if t_id and t_id in t_busy:
                        with open('trace_wed_thu.txt', 'a') as f:
                            f.write(f"Teacher {t_name} busy Wed: {t_busy[t_id].get('Wednesday', set())}\n")
                            f.write(f"Teacher {t_name} busy Thu: {t_busy[t_id].get('Thursday', set())}\n")
            if diagnostics is not None:
                diagnostics['subject'] = sub.name

            # ENFORCEMENT RULE: Max 1 appearance per day per section
            is_non_academic = sub.name.strip().upper() in ['HOMEROOM', 'BREAK']
            if not is_non_academic:
                already_assigned = any(
                    entry.get('subject_name', '').strip().upper() == sub.name.strip().upper()
                    for entry in current_path
                )
                if already_assigned:
                    if diagnostics is not None:
                        diagnostics['classification'] = f"Duplicate subject '{sub.name}' prevented on the same day"
                    continue

            dur = cfg['spec_dur'] if cfg['is_special'] else sub.duration_mins
            
            overlaps_break = any(not (cursor + dur <= b_s or cursor >= b_e) for b_s, b_e in cfg['breaks'] + cfg.get('blocked_slots', []))
            if overlaps_break: 
                continue 

            future_for_lcv = remaining_subs[:i] + remaining_subs[i+1:]
            
            def _lcv_teacher_score(t):
                if not future_for_lcv:
                    return len(t_busy[t.id][day])
                eliminations = 0
                proposed_slots = set(range(cursor, cursor + dur, 5))
                for rs in future_for_lcv:
                    rs_dur = cfg['spec_dur'] if cfg['is_special'] else rs.duration_mins
                    if t not in sub_to_teachers.get(rs.id, []):
                        continue
                    scan = cursor + dur
                    lost = 0
                    while scan + rs_dur <= cfg['end']:
                        candidate = set(range(scan, scan + rs_dur, 5))
                        if not candidate.isdisjoint(proposed_slots | t_busy[t.id][day]):
                            lost += 1
                        scan += rs_dur
                    eliminations += lost
                # True Weekly Load Tracking
                weekly_load = sum(len(t_busy[t.id][d]) for d in t_busy[t.id])
                load_tiebreak = weekly_load * 0.001
                
                # Global Scarcity Penalty
                scarcity_penalty = teacher_global_demand.get(t.id, 0) if teacher_global_demand else 0
                
                # Target Bonus/Penalty
                target_penalty = 0
                target = teacher_target_limits.get((t.id, sub.id))
                if target is not None:
                    # Approximation for LCV, we assume a slight bonus to keep them available for their target.
                    target_penalty = -2
                
                return eliminations + load_tiebreak + scarcity_penalty + target_penalty
            
            c_teachers = sorted([t for t in sub_to_teachers.get(sub.id, []) if t is not None], key=_lcv_teacher_score)
            if sec.id == 7 and sub.id == 3:
                print(f"TRACE solve_day_sequence: day={day}, c_teachers={[t.id for t in c_teachers]}")
            if not c_teachers and diagnostics is not None:
                diagnostics['classification'] = "Insufficient or missing teachers"
                diagnostics['subject'] = sub.name
            
            if sub.requires_lab:
                if getattr(sub, 'lab_room_id', None) is not None:
                    c_rooms = [r for r in classrooms if r.id == sub.lab_room_id]
                else:
                    c_rooms = [r for r in classrooms if r.room_type == 'Laboratory' and r.building in [sec.department, 'Both']]
            else:
                c_rooms = [r for r in classrooms if r.id == sec.room_id] if sec.room_id else []

            slots = set(range(cursor, cursor + dur, 5))
            for t in c_teachers:
                is_valid, _soft_penalty = validate_teacher_placement(
                    t, day, cursor, dur, t_busy[t.id][day],
                    check_db=True, ignore_db_state=ignore_db_state,
                    soft_tolerances=soft_tolerances, diagnostics=diagnostics
                )
                if not is_valid:
                    continue
                
                if not c_rooms:
                    if diagnostics is not None: diagnostics['classification'] = "Room unavailable (No matching room)"
                    continue

                for r in c_rooms:
                    if not slots.isdisjoint(r_busy[r.id][day]): 
                        if diagnostics is not None: diagnostics['classification'] = f"ROOM FAILURE: Required type '{'Laboratory' if sub.requires_lab else 'Standard'}'. Available: {len(c_rooms)}. Conflicts prevent assignment."
                        continue
                        
                    if not check_resource_availability(r.id, day, min_to_time(cursor), 'room', min_to_time(cursor + dur), ignore_db=ignore_db_state):
                        if diagnostics is not None: diagnostics['classification'] = f"ROOM FAILURE: Database DB Conflict (Hard Lock)"
                        continue

                    t_busy[t.id][day].update(slots)
                    r_busy[r.id][day].update(slots)
                    
                    slot_entry = {
                        'section_id': sec.id, 'subject_id': sub.id, 'subject_name': sub.name, 'teacher_id': t.id, 'room_id': r.id, 
                        'day': day, 'start': min_to_time(cursor), 'end': min_to_time(cursor + dur),
                        'is_soft_break_override': False,
                        'is_pinned': False
                    }
                    if _soft_penalty:
                        slot_entry['_soft_penalty'] = _soft_penalty
                    
                    future_subs = remaining_subs[:i] + remaining_subs[i+1:]
                    if future_subs and not _forward_check(future_subs, day, cursor + dur, t_busy, r_busy, sub_to_teachers, cfg, sec, diagnostics):
                        t_busy[t.id][day].difference_update(slots)
                        r_busy[r.id][day].difference_update(slots)
                        continue
                    
                    res = solve_day_sequence(sec, day, cursor + dur, future_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, soft_tolerances, best_partial, current_path + [slot_entry], teacher_global_demand, pattern_history)
                    if res is not None:
                        return [slot_entry] + res
                    
                    t_busy[t.id][day].difference_update(slots)
                    r_busy[r.id][day].difference_update(slots)

        # 3. SLIDING CURSOR
        slack = (cfg['end'] - cursor) - total_dur
        if slack >= 5:
            return solve_day_sequence(sec, day, cursor + 5, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, soft_tolerances, best_partial, current_path, teacher_global_demand, pattern_history)
        else:
            if diagnostics is not None and not diagnostics.get('classification'):
                diagnostics['classification'] = "Zero-slack shift saturation"
                diagnostics['remaining_shift_cap'] = cfg['end'] - cursor
                diagnostics['required_duration'] = total_dur
            return None

    def build_pattern_history(placements, section_obj):
        ph = {}
        for p in placements:
            if p.get('section_id') != section_obj.id: continue
            if p.get('subject_id') and p.get('start') and p.get('day'):
                p_cfg = get_section_day_config(section_obj, p['day'])
                if p_cfg:
                    cfg_start = p_cfg['start'] if isinstance(p_cfg['start'], int) else time_to_min(p_cfg['start'])
                    ph.setdefault(p['subject_id'], set()).add(time_to_min(p['start']) - cfg_start)
        return ph

    # Pre-map teachers per (subject_id, grade_level)
    teachers_by_sub_gl = {}
    for sub in subjects:
        if sub is None: continue
        teachers_by_sub_gl[sub.id] = {}
        for gl_val in ['7', '8', '9', '10', '11', '12']:
            subject_qualified = [t for t in teachers if sub.name.strip() in [s_name.strip() for s_name in (t.subjects or '').split(',')]]
            
            if sub.department == 'SHS':
                eligible = [t for t in subject_qualified if (gl_match(gl_val, t.grade_levels) or t.department == 'Both' or getattr(t, 'is_hybrid', False)) and (t.department in ['SHS', 'Both'] or getattr(t, 'is_hybrid', False))]
            else:
                eligible = [t for t in subject_qualified if (gl_match(gl_val, t.grade_levels) or t.department == 'Both') and (t.department in ['JHS', 'Both'])]
            
            teachers_by_sub_gl[sub.id][gl_val] = eligible

    # --- GLOBAL TEACHER SCARCITY CALCULATION ---
    teacher_global_demand = collections.defaultdict(float)
    for sub in subjects:
        if sub is None: continue
        for gl_val in ['7', '8', '9', '10', '11', '12']:
            eligible = teachers_by_sub_gl[sub.id].get(gl_val, [])
            if eligible:
                demand_weight = 1.0 / len(eligible)
                for t in eligible:
                    teacher_global_demand[t.id] += demand_weight


    # =========================================================================
    # PHASE 1: DETERMINISTIC TEACHER ALLOCATION
    # =========================================================================
    phase1_allocation = {} # (section.id, subject.id) -> teacher.id
    phase1_audit_log = []
    
    # 1. Group Demand by (Subject, Grade)

    demand_groups = collections.defaultdict(list)
    for sec in target_sections:
        if sec is None: continue
        for sub in sections_requirements.get(sec.id, []):
            demand_groups[(sub.id, str(sec.grade_level))].append(sec)
            
    # Deterministic sorting of demand
    print(f"DEBUG PHASE 1: demand_groups len = {len(demand_groups)}")
    for k in demand_groups:
        if phase == 'jhs':
            sub_id_val, grade_val = k
            sub_qualified_tids = [t.id for t in teachers_by_sub_gl.get(sub_id_val, {}).get(grade_val, [])]
            demand_groups[k].sort(key=lambda sec: (0 if sec.adviser_id in sub_qualified_tids else 1, sec.id))
        else:
            demand_groups[k].sort(key=lambda sec: sec.id)
        
    # Helper to calculate available capacity
    teacher_assigned_slots = collections.defaultdict(int)
    def phase1_remaining_cap(t_id):
        # theoretically 480 mins/day = 96 slots/day = 480 slots/week
        # We don't have time slots yet, just use meetings limit
        # actually, standard teacher capacity is max_hours_per_day
        t_obj = next((t for t in teachers if t.id == t_id), None)
        max_slots = (t_obj.max_hours_per_day * 60 * len(days)) // 5 if t_obj else 480
        return max_slots - teacher_assigned_slots[t_id]

    # Process each subject/grade demand group
    for (sub_id, grade), secs in sorted(demand_groups.items(), key=lambda x: (x[0][0], x[0][1])):
        sub_obj = next((s for s in subjects if s.id == sub_id), None)
        if not sub_obj: continue
        
        req_slots = (sub_obj.duration_mins * sub_obj.meetings_per_week) // 5
        
        # Eligible teachers
        def apply_adviser_rule_ph1(eligible_list, sec_object):
            if sec_object.adviser_id:
                for t in eligible_list:
                    if t.id == sec_object.adviser_id:
                        return [t]
            return eligible_list

        for sec in secs:
            eligible = apply_adviser_rule_ph1(teachers_by_sub_gl.get(sub_obj.id, {}).get(grade, []), sec)
            if not eligible:
                phase1_audit_log.append({
                    'Teacher': 'NONE',
                    'Subject': sub_obj.name,
                    'Grade': grade,
                    'Section': sec.name,
                    'Target': 0,
                    'Allocated': 0,
                    'Status': 'FAILED_NO_QUALIFIED_TEACHER'
                })
                continue
                
            assigned_t = None
            
            # Priority 1: Exact Target Fulfillment
            target_teachers = []
            for t in eligible:
                target = teacher_target_limits.get((t.id, sub_obj.id), 0)
                current = len([k for k, v in phase1_allocation.items() if v == t.id and k[1] == sub_obj.id])
                if target > current:
                    target_teachers.append((t, target - current))
                    
            target_teachers.sort(key=lambda x: (-x[1], teacher_assigned_slots[x[0].id]))
            
            for t, _ in target_teachers:
                if phase1_remaining_cap(t.id) >= req_slots:
                    assigned_t = t
                    break
                    
            if assigned_t:
                phase1_allocation[(sec.id, sub_obj.id)] = assigned_t.id
                teacher_assigned_slots[assigned_t.id] += req_slots
                phase1_audit_log.append({
                    'Teacher': assigned_t.name,
                    'Subject': sub_obj.name,
                    'Grade': grade,
                    'Section': sec.name,
                    'Target': teacher_target_limits.get((assigned_t.id, sub_obj.id), 0),
                    'Allocated': 1,
                    'Status': 'COMPLETE'
                })
                continue
                
            # Priority 2: Fallback to same subject + same grade
            eligible.sort(key=lambda t: (-phase1_remaining_cap(t.id), t.id))
            for t in eligible:
                if phase1_remaining_cap(t.id) >= req_slots:
                    assigned_t = t
                    break
                    
            if assigned_t:
                phase1_allocation[(sec.id, sub_obj.id)] = assigned_t.id
                teacher_assigned_slots[assigned_t.id] += req_slots
                phase1_audit_log.append({
                    'Teacher': assigned_t.name,
                    'Subject': sub_obj.name,
                    'Grade': grade,
                    'Section': sec.name,
                    'Target': teacher_target_limits.get((assigned_t.id, sub_obj.id), 0),
                    'Allocated': 1,
                    'Status': 'FALLBACK'
                })
                continue
                
            # Impossible to assign
            phase1_audit_log.append({
                'Teacher': 'NONE',
                'Subject': sub_obj.name,
                'Grade': grade,
                'Section': sec.name,
                'Target': 0,
                'Allocated': 0,
                'Status': 'FAILED_INSUFFICIENT_CAPACITY'
            })
            
    # Diagnostic hook for audit
    
    
    # Dynamic detection of JHS cross-shift teachers
    from collections import defaultdict
    t_shifts = defaultdict(set)
    for (sec_id, sub_id), t_id in phase1_allocation.items():
        sec_obj = next((s for s in target_sections if s.id == sec_id), None)
        if sec_obj and sec_obj.department == 'JHS':
            try:
                cfg_sec = get_section_day_config(sec_obj, 'Monday')
                start_val = cfg_sec.get('start', 0)
                start_m = time_to_min(start_val) if isinstance(start_val, str) else start_val
                if start_m < 720:
                    t_shifts[t_id].add('AM')
                else:
                    t_shifts[t_id].add('PM')
            except Exception:
                gl = str(sec_obj.grade_level)
                if gl in ['7', '8', 'Grade 7', 'Grade 8']:
                    t_shifts[t_id].add('AM')
                else:
                    t_shifts[t_id].add('PM')
    cross_shift_teachers_set = {t_id for t_id, shifts in t_shifts.items() if 'AM' in shifts and 'PM' in shifts}
    
    constraint_scores = {}
    if enable_teacher_subject_priority:
        qual_count = collections.defaultdict(int)
        for (t_id, s_id) in teacher_target_limits.keys():
            qual_count[s_id] += 1
            
        for (t_id, s_id), target_secs in teacher_target_limits.items():
            s_obj = next((s for s in subjects if s and s.id == s_id), None)
            if not s_obj: continue
            
            meetings = getattr(s_obj, 'meetings_per_week', 0) or 0
            duration = getattr(s_obj, 'duration_mins', 0) or 0
            pair_mins = target_secs * meetings * duration
            
            t_total_mins = teacher_assigned_slots.get(t_id, 0)
            q_teachers = max(1, qual_count[s_id])
            
            score = (pair_mins + t_total_mins) / q_teachers
            constraint_scores[(t_id, s_id)] = score

    # Single Deterministic Pass (Minimum Working Model)
    # deferred_sessions: collects ZERO_SLACK-trimmed sessions across ALL sections
    # so the third-pass alternate-day recovery can act on the full set.
    # Must be declared here (outside the attempt loop) to avoid per-section resets.
    deferred_sessions = []
    max_attempts = 1
    for attempt in range(max_attempts):
        if is_stopped():
            update_progress(100, "Generation cancelled by user.")
            break
        
        prog = 10
        elapsed = int(time.time() - start_time_proc)
        msg = f"Stabilization Pass: Placing subjects (Phase: {phase.upper()})"
        if progress_callback:
            progress_callback(prog, f"{msg} | time:{elapsed}")
            
        current_sch, current_failed = list(global_batch_placements), []
        t_busy = {t.id: {d: set() for d in days} for t in teachers}
        r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        
        # Inject Batch Placements into busy tracking
        for bp in global_batch_placements:
            if bp['teacher_id'] in t_busy and bp['day'] in days:
                s_m, e_m = time_to_min(bp['start']), time_to_min(bp['end'])
                t_busy[bp['teacher_id']][bp['day']].update(range(s_m, e_m, 5))
            if bp['room_id'] in r_busy and bp['day'] in days:
                s_m, e_m = time_to_min(bp['start']), time_to_min(bp['end'])
                r_busy[bp['room_id']][bp['day']].update(range(s_m, e_m, 5))
        
        diagnostics_trace = []

        if locked_cross_phase:
            for l_s in locked_cross_phase:
                if l_s.teacher_id in t_busy and l_s.day_of_week in days:
                    s_m, e_m = time_to_min(l_s.start_time), time_to_min(l_s.end_time)
                    t_busy[l_s.teacher_id][l_s.day_of_week].update(range(s_m, e_m, 5))
                if l_s.room_id in r_busy and l_s.day_of_week in days:
                    s_m, e_m = time_to_min(l_s.start_time), time_to_min(l_s.end_time)
                    r_busy[l_s.room_id][l_s.day_of_week].update(range(s_m, e_m, 5))
        
        def get_hierarchy_keys(sec):
            gl = str(sec.grade_level).upper().replace('GRADE', '').strip()
            is_pm = settings.get(f'jhs_pm_grade_{gl}') in ['active', 'on']
            shift_rank = 1 if is_pm else 0
            domain_rank = 0 if sec.department == 'JHS' else 1
            if sec.department == 'JHS':
                block_rank = 0 if gl in ['7', '8'] else 1
            else: 
                block_rank = 0 if gl == '11' else 1
            priority_rank = 0 if sec.is_section_a else 1
            return (shift_rank, domain_rank, block_rank, priority_rank, sec.id)

        def apply_adviser_rule(eligible_list, sec_object):
            if sec_object.adviser_id:
                for t in eligible_list:
                    if t.id == sec_object.adviser_id:
                        return [t]
            return eligible_list

        shuffled_sections = sorted(target_sections, key=get_hierarchy_keys)
        if shuffle_sections:
            random.shuffle(shuffled_sections)
            
        # --- NEW: Generic Predictive Teacher Load Balancing Heuristic ---
        unassigned_mandatory_slots = {t.id: 0 for t in teachers}
        for sec_calc in target_sections:
            for s_calc in sections_requirements.get(sec_calc.id, []):
                elig_calc = apply_adviser_rule(teachers_by_sub_gl.get(s_calc.id, {}).get(str(sec_calc.grade_level), []), sec_calc)
                if len(elig_calc) == 1:
                    slots = (s_calc.duration_mins * s_calc.meetings_per_week) // 5
                    unassigned_mandatory_slots[elig_calc[0].id] += slots
        # --------------------------------------------------------------
            
        for sec in shuffled_sections:
            # --- NEW: Deduct actively assigned mandatory slots ---
            for s_calc in sections_requirements.get(sec.id, []):
                elig_calc = apply_adviser_rule(teachers_by_sub_gl.get(s_calc.id, {}).get(str(sec.grade_level), []), sec)
                if len(elig_calc) == 1:
                    slots = (s_calc.duration_mins * s_calc.meetings_per_week) // 5
                    unassigned_mandatory_slots[elig_calc[0].id] = max(0, unassigned_mandatory_slots[elig_calc[0].id] - slots)
            # -----------------------------------------------------
            
            if sec.department == 'SHS' and (not sec.track or str(sec.track).strip() == ''):
                if diagnostic_mode:
                    if False: current_failed.append({
                        'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level),
                        'day': 'Any', 'reason_code': 'TRACK_MISMATCH',
                        'reason': f"TRACK FAILURE: Empty track assignment for SHS section '{sec.name}'. Cannot map curriculum.",
                        'reason_raw': 'TRACK FAILURE: Empty track assignment',
                        'subject': 'All', 'needs_mins': 0, 'avail_mins': 0, 'soft_attempted': False
                    })
            
            sec_subs = sections_requirements.get(sec.id, [])
            sec_teachers_map = {}
            valid_sec_subs = []
            for s in sec_subs:
                eligible = apply_adviser_rule(teachers_by_sub_gl[s.id][str(sec.grade_level)], sec)
                assigned_t_id = phase1_allocation.get((sec.id, s.id))
                assigned_t = next((t for t in eligible if t.id == assigned_t_id), None)
                if assigned_t:
                    sec_teachers_map[s.id] = [assigned_t]
                    valid_sec_subs.append(s)
                else:
                    sec_teachers_map[s.id] = []
                    # 1. PRE-SCHEDULER CHECK: Missing Teacher Configuration
                    _diag_key = f"{s.id}-{sec.grade_level}"
                    if _diag_key not in _logged_tq_diag:
                        _logged_tq_diag.add(_diag_key)
                        
                        # Fallback mechanism to ensure metadata integrity
                        orig_sub = next((x for x in subjects if x.id == s.id), None)
                        sub_name = getattr(orig_sub, 'name', None) or getattr(s, 'name', None) or 'Unknown'
                        sub_gl = getattr(orig_sub, 'grade_level', None) or getattr(s, 'grade_level', None) or str(sec.grade_level)
                        human_readable_entity = f"{sub_name} (Grade {sub_gl})"
                        
                        excluded_trace.append({
                            'Subject Name': sub_name,
                            'Subject ID': s.id,
                            'Required Grade Level': str(sec.grade_level),
                            'Subject Grade Level': str(sub_gl),
                            'Reason': 'No qualified teacher found for subject-grade combination',
                            'Affected Stage': 'Teacher Qualification Layer',
                            'Suggested Action': 'Assign a qualified teacher or adjust subject grade level',
                            'failure_type': 'Teacher Qualification Mismatch',
                            'classification_level': 'WARNING',
                            'entity': human_readable_entity,
                            'entity_type': 'Subject',
                            'reason': 'No qualified teacher found for subject-grade combination',
                            'section': sec.name,
                            'dept': sec.department,
                            'grade': str(sec.grade_level),
                            'track': str(sec.track) if getattr(sec, 'track', None) else None,
                            'subject': sub_name
                        })

                    if diagnostic_mode:
                        req_secs = sum(1 for sx in target_sections if sx.department == s.department and gl_match(str(sx.grade_level), s.grade_level) and (sx.department != 'SHS' or track_match(sx.track.name if getattr(sx, 'track', None) else '', ','.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '')))
                        shortage_mins = req_secs * getattr(s, 'duration_mins', 0) * getattr(s, 'meetings_per_week', 0)
                        msg = f"TEACHER FAILURE: Subject '{s.name}' needs {req_secs} sections. Qualified teachers: 0. Shortage: {shortage_mins}m."
                    else:
                        msg = 'No eligible teachers assigned in database'
                    if False: current_failed.append({
                        'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 
                        'day': 'Any', 'reason_code': 'MISSING_TEACHER_CONFIGURATION', 
                        'reason': msg,
                        'reason_raw': 'No eligible teachers assigned in database',
                        'subject': s.name, 'needs_mins': getattr(s, 'duration_mins', 0), 'avail_mins': 0, 'soft_attempted': False
                    })
            
            sec_subs = valid_sec_subs
            
            total_required = sum(s.duration_mins * s.meetings_per_week for s in sec_subs)
            total_available = 0
            for d in days:
                cfg_t = get_section_day_config(sec, d)
                b_mins = sum((b_e - b_s) for b_s, b_e in cfg_t['breaks'])
                total_available += (cfg_t['end'] - cfg_t['start']) - b_mins
            
            # 2. PRE-SCHEDULER CHECK: Curriculum vs Capacity
            if total_required > total_available:
                get_sub_demand = lambda x: (getattr(x, 'duration_mins', 0) or 0) * (getattr(x, 'meetings_per_week', 0) or 0)
                deficit = total_required - total_available
                sorted_subs_diag = sorted(list(sec_subs), key=lambda x: -get_sub_demand(x))
                
                # Build enhanced block reason for UI using HTML tags for formatting
                top_subs_html = "<br>".join([f"&bull; {x.name}: {get_sub_demand(x)} min" for x in sorted_subs_diag[:3]])
                enhanced_reason_raw = (
                    "Weekly curriculum demand exceeds physical shift capacity.<br><br>"
                    f"Required Weekly Load: {total_required} min<br>"
                    f"Available Capacity: {total_available} min<br>"
                    f"Deficit: {deficit} min<br><br>"
                    f"Top Contributors:<br>{top_subs_html}"
                )
                
                if diagnostic_mode:
                    top_subs = ", ".join([f"{x.name} ({get_sub_demand(x)}m)" for x in sorted_subs_diag[:3]])
                    msg = f"CAPACITY FAILURE: Required: {total_required}m | Available: {total_available}m | Deficit: {deficit}m | Top Contributors: {top_subs}"
                else:
                    msg = 'Weekly curriculum demand exceeds physical shift capacity'
                    
                if False: current_failed.append({
                    'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 
                    'day': 'Week', 'reason_code': 'OVERCAPACITY_WARNING', 
                    'reason': msg,
                    'reason_raw': enhanced_reason_raw,
                    'subject': 'Multiple', 'needs_mins': total_required, 'avail_mins': total_available, 'soft_attempted': False
                })
            
            overload_ratio = total_required / total_available if total_available > 0 and total_required > total_available else 1.0
            
            # using global copy module
            backup_t_busy = {t_id: {d: set(t_busy[t_id][d]) for d in days} for t_id in t_busy}
            backup_r_busy = {r_id: {d: set(r_busy[r_id][d]) for d in days} for r_id in r_busy}
            backup_sch = list(current_sch)
            backup_failed = list(current_failed)
            
            locked_teacher_idx = {s.id: 0 for s in sec_subs}
            reallocation_attempts = {}
            
            while True:
                locked_sec_teachers_map = {}
                for s in sec_subs:
                    original_list = sec_teachers_map[s.id]
                    idx = locked_teacher_idx[s.id]
                    if idx < len(original_list):
                        locked_sec_teachers_map[s.id] = [original_list[idx]]
                        if s.id == 2 and sec.id == 8:
                            print(f"DEBUG MAP BUILD: sec 8 sub 2 locked to {[t.id for t in locked_sec_teachers_map[s.id]]}")
                    else:
                        locked_sec_teachers_map[s.id] = []
                
                dynamic_days_pools = {d: [] for d in days}
                if enable_teacher_subject_priority:
                    def get_sub_priority(s):
                        assigned_t = locked_sec_teachers_map.get(s.id, [None])[0]
                        score = constraint_scores.get((assigned_t.id, s.id), 0) if assigned_t else 0
                        return (-score, -(s.duration_mins * s.meetings_per_week))
                    sorted_subs = sorted(list(sec_subs), key=get_sub_priority)
                else:
                    sorted_subs = sorted(list(sec_subs), key=lambda s: -(s.duration_mins * s.meetings_per_week))
                
                # --- DYNAMIC FREE SLOT DISTRIBUTION (JHS) / ORIGINAL (SHS) ---
                import math
                _rem = sum(s.meetings_per_week for s in sorted_subs)
                _target_caps = {}
                if sec.department == 'SHS':
                    # Restore original SHS distribution logic
                    for _i, _d in enumerate(days):
                        _rem_days = len(days) - _i
                        _cap = int(math.ceil(_rem / _rem_days)) if _rem_days > 0 else _rem
                        _target_caps[_d] = _cap
                        _rem -= _cap
                else:
                    # Apply dynamic free slot distributor for JHS
                    _day_caps = {}
                    for _d in days:
                        _cfg = get_section_day_config(sec, _d)
                        _break_mins = sum((b_end - b_start) for b_start, b_end in _cfg['breaks'] + _cfg.get('blocked_slots', []))
                        _shift_capacity = (_cfg['end'] - _cfg['start']) - _break_mins
                        if _cfg['is_special'] and _cfg['extra_sub']:
                            _shift_capacity -= _cfg['spec_dur']
                        period_len = 50
                        _day_caps[_d] = max(0, _shift_capacity // period_len)
                    _total_cap = sum(_day_caps.values())
                    for _d in days:
                        if _total_cap > 0:
                            _target_caps[_d] = int(math.ceil(_rem * (_day_caps[_d] / _total_cap)))
                        else:
                            _target_caps[_d] = 0
                # --------------------------------------
                
                local_failed = []
                for s in sorted_subs:
                    freq = s.meetings_per_week
                    
                    # --- BATCH-LOCK AWARE DISTRIBUTION ---
                    b_id = getattr(s, 'locked_batch_id', None)
                    if b_id and b_id in batch_time_locks:
                        locked_days = list(batch_time_locks[b_id].keys())
                        
                        cfg_error = None
                        if len(locked_days) < freq:
                            cfg_error = f"Batch Configuration Error: Batch {b_id} provides {len(locked_days)} locked days but subject {s.name} requires {freq} meetings per week."
                        else:
                            for d in locked_days[:freq]:
                                if d not in days:
                                    cfg_error = f"Batch Configuration Error: Locked day '{d}' is not in the active school calendar."
                                    break
                                l_start = batch_time_locks[b_id][d]
                                cfg_temp = get_section_day_config(sec, d)
                                dur = cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins
                                if l_start + dur > cfg_temp['end']:
                                    cfg_error = f"Batch Configuration Error: Locked time slot on {d} ({l_start}-{l_start+dur}) exceeds shift capacity for {s.name}."
                                    break
                                if any(not (l_start + dur <= b_s or l_start >= b_e) for b_s, b_e in cfg_temp['breaks'] + cfg_temp.get('blocked_slots', [])):
                                    cfg_error = f"Batch Configuration Error: Locked time slot on {d} overlaps with a break for {s.name}."
                                    break
                        
                        if cfg_error:
                            local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': 'Multiple', 'reason_code': 'BATCH_CONFIG_ERROR', 'reason': cfg_error, 'reason_raw': cfg_error, 'subject': s.name, 'needs_mins': s.duration_mins, 'avail_mins': 0, 'teacher': '', 'soft_attempted': False, 'subject_id': s.id, 'subject_name': s.name, 'section_id': sec.id, 'teacher_id': None, 'room_id': None, 'is_pinned': False})
                            continue
                            
                        # Assign directly to the first `freq` locked days and bypass distributor scoring
                        for d in locked_days[:freq]:
                            dynamic_days_pools[d].append(s)
                        continue
                    # ---------------------------------------

                    eligible_for_s = locked_sec_teachers_map.get(s.id, [])
                    for _ in range(freq):
                        best_day = None
                        best_score = float('inf')
                        for d in days:
                            cfg_temp = get_section_day_config(sec, d)
                            current_day_dur = sum(cfg_temp['spec_dur'] if cfg_temp['is_special'] else sub.duration_mins for sub in dynamic_days_pools[d])
                            dist_penalty = dynamic_days_pools[d].count(s) * 1000
                            
                            # --- LOCALE TARGET CAPACITY PENALTY ---
                            _cap = _target_caps.get(d, 99)
                            if len(dynamic_days_pools[d]) >= _cap:
                                dist_penalty += 20000  # Strong soft penalty to push excess slots to later days
                            else:
                                _fill_ratio = len(dynamic_days_pools[d]) / max(1, _cap)
                                _d_idx = days.index(d) if d in days else 0
                                dist_penalty += _fill_ratio * 5000 + _d_idx * 800
                            # --------------------------------------
                            
                            if s.name.strip().upper() not in ['HOMEROOM', 'BREAK']:
                                if any(sub.name.strip().upper() == s.name.strip().upper() for sub in dynamic_days_pools[d]):
                                    dist_penalty += 1000000  # Blocking penalty to prevent duplicates per day

                            dur_penalty = current_day_dur / 60.0
                            break_mins = sum((b_end - b_start) for b_start, b_end in cfg_temp['breaks'] + cfg_temp.get('blocked_slots', []))
                            shift_capacity = (cfg_temp['end'] - cfg_temp['start']) - break_mins
                            if cfg_temp['is_special'] and cfg_temp['extra_sub']:
                                shift_capacity -= cfg_temp['spec_dur']
                            cap_penalty = 0
                            projected_mins = current_day_dur + (cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins)
                            if projected_mins > shift_capacity:
                                cap_penalty = (projected_mins - shift_capacity) * (100 * min(overload_ratio, 2.0))
                            
                            # Cross-section teacher saturation penalty:
                            # Measure how loaded the eligible teachers for this subject
                            # already are on day d (from all previously scheduled sections).
                            # This steers the distributor away from days where shared teachers
                            # are already heavily concentrated, preventing artificial saturation.
                            teacher_sat_penalty = 0.0
                            if eligible_for_s:
                                total_teacher_mins_on_day = sum(
                                    len(t_busy[t.id][d]) * 5
                                    for t in eligible_for_s
                                    if t is not None and t.id in t_busy
                                )
                                # Normalize by pool size and max daily capacity
                                avg_teacher_load_on_day = total_teacher_mins_on_day / len(eligible_for_s)
                                max_daily_cap = eligible_for_s[0].max_hours_per_day if eligible_for_s else 360
                                teacher_sat_penalty = ((avg_teacher_load_on_day / max_daily_cap) ** 3) * 5000

                            # ── SOFT PENALTY 1: High-frequency subject clustering ──────────────
                            # Subjects with freq ≥ 3/week (TLE, MAPEH, VE, AP …) should spread
                            # across the week. Penalise days that already host another high-freq
                            # session so sessions land on distinct days wherever possible.
                            # Weight: 800 per existing high-freq neighbour (non-blocking).
                            _HF_THRESH = 3
                            clustering_penalty = 0.0
                            if freq >= _HF_THRESH:
                                _hf_neighbours = sum(
                                    1 for _sx in dynamic_days_pools[d]
                                    if getattr(_sx, 'meetings_per_week', 0) >= _HF_THRESH
                                    and _sx.id != s.id
                                )
                                clustering_penalty = _hf_neighbours * 800

                            # ── SOFT PENALTY 2: Day congestion + Friday aversion ──────────────
                            # Discourage over-packing any single day (> 3 subjects already
                            # queued). Add a mild extra nudge away from Friday specifically
                            # for high-frequency subjects — this is where FC conflicts most
                            # often materialise. Friday is never hard-blocked: the penalty only
                            # raises cost so other days win when they are equally viable.
                            _day_load = len(dynamic_days_pools[d])
                            congestion_penalty = max(0, _day_load - 3) * 100
                            if d == 'Friday' and freq >= _HF_THRESH:
                                congestion_penalty += 600   # ≈ cost of one extra HF neighbour

                            # ── SOFT PENALTY 3: Upstream teacher viability signal ─────────────
                            # Check whether any eligible teacher still has daily-load headroom
                            # for this subject on day d. If all teachers are already at or near
                            # their per-day cap, raise the cost as a soft upstream FC signal so
                            # the distributor steers away before the solver even runs. This
                            # reduces in-solver FC conflicts without touching FC itself.
                            viability_penalty = 0.0
                            if eligible_for_s:
                                _any_viable = any(
                                    (len(t_busy[t.id][d]) * 5 + s.duration_mins)
                                    <= t.max_hours_per_day
                                    for t in eligible_for_s
                                    if t is not None and t.id in t_busy
                                )
                                if not _any_viable:
                                    viability_penalty = 3000  # strong but non-blocking

                            # ── SOFT PENALTY 4: Teacher slot-depth richness ───────────────────
                            # Counts how many eligible teachers can still fit a full contiguous
                            # block of s.duration_mins on day d by scanning actual free windows
                            # (mirrors what FC does mid-solve, applied upstream in distributor).
                            # Days where fewer teachers have viable free blocks are penalised;
                            # days with deep availability across the pool are preferred.
                            # Weight: 400 per "missing" viable teacher (non-blocking).
                            teacher_depth_penalty = 0.0
                            if eligible_for_s:
                                _s_dur_eff = (cfg_temp['spec_dur'] if cfg_temp['is_special']
                                              else s.duration_mins)
                                _cfg_s = cfg_temp['start']
                                _cfg_e = cfg_temp['end']
                                _viable_ct = 0
                                for _t in eligible_for_s:
                                    if _t is None or _t.id not in t_busy:
                                        continue
                                    _t_busy_d = t_busy[_t.id][d]
                                    _scan = _cfg_s
                                    while _scan + _s_dur_eff <= _cfg_e:
                                        if set(range(_scan, _scan + _s_dur_eff, 5)).isdisjoint(
                                            _t_busy_d
                                        ):
                                            _viable_ct += 1
                                            break
                                        _scan += 5
                                teacher_depth_penalty = (
                                    max(0, len(eligible_for_s) - _viable_ct) * 400
                                )

                            # ── SOFT PENALTY 5: Adjacent-day teacher saturation ───────────────
                            # For high-frequency subjects, sum the load ratio of the eligible
                            # teacher pool on the days immediately before and after candidate
                            # day d. A heavily loaded adjacent day signals that the same pool
                            # will be exhausted across consecutive days (e.g. TLE Mon+Tue+Wed).
                            # Steers multi-session subjects toward days with fresh teacher pools.
                            adj_penalty = 0.0
                            if freq >= _HF_THRESH and eligible_for_s:
                                _d_idx = days.index(d) if d in days else -1
                                _adj_load_sum = 0.0
                                for _offset in (-1, 1):
                                    _adj_idx = _d_idx + _offset
                                    if 0 <= _adj_idx < len(days):
                                        _adj_d = days[_adj_idx]
                                        for _t in eligible_for_s:
                                            if _t is None or _t.id not in t_busy:
                                                continue
                                            _t_max = _t.max_hours_per_day
                                            if _t_max > 0:
                                                _adj_load_sum += (
                                                    len(t_busy[_t.id][_adj_d]) * 5 / _t_max
                                                )
                                adj_penalty = _adj_load_sum * 150

                            # ── SOFT PENALTY 6: Mid-week slot bias for high-freq subjects ──────
                            # TLE, MAPEH, VE and AP benefit most from mid-week placement:
                            # teachers are less fatigued and more capacity remains.
                            # Monday and Friday are gently discouraged (not blocked);
                            # Tuesday and Thursday receive a mild preference bonus (-100).
                            # Wednesday is neutral — already well-distributed in practice.
                            midweek_penalty = 0.0
                            if freq >= _HF_THRESH:
                                if d in ('Monday', 'Friday'):
                                    midweek_penalty = 300
                                elif d in ('Tuesday', 'Thursday'):
                                    midweek_penalty = -100  # preference bonus

                            # ── SOFT PENALTY 7: Near-capacity teacher proportion ──────────────
                            # Quadratic curve on the fraction of eligible teachers within one
                            # session of their daily cap. Activates gradually before any teacher
                            # fully saturates (softer than viability_penalty which fires at 100%).
                            # Gives the distributor a progressive early-warning signal.
                            near_cap_penalty = 0.0
                            if eligible_for_s:
                                _near_ct = sum(
                                    1 for _t in eligible_for_s
                                    if _t is not None and _t.id in t_busy
                                    and (len(t_busy[_t.id][d]) * 5 + s.duration_mins)
                                    > _t.max_hours_per_day * 0.85
                                )
                                _nc_ratio = _near_ct / max(1, len(eligible_for_s))
                                near_cap_penalty = (_nc_ratio ** 2) * 1500

                            score = (dist_penalty + dur_penalty + cap_penalty
                                     + teacher_sat_penalty + clustering_penalty
                                     + congestion_penalty + viability_penalty
                                     + teacher_depth_penalty + adj_penalty
                                     + midweek_penalty + near_cap_penalty)
                            if score < best_score:
                                best_score = score
                                best_day = d
                        dynamic_days_pools[best_day].append(s)
    
                # 3. PRE-SCHEDULER CHECK: Proactive ZERO_SLACK Redistribution
                _TRIM_PROTECTED = {
                    'MATH', 'MATHEMATICS', 'ENGLISH', 'SCIENCE', 'FILIPINO', 'TLE', 'MAPEH',
                    'VALUES EDUCATION', 'ESP', 'EDUKASYON SA PAGPAPAKATAO', 'VE',
                    'ARALING PANLIPUNAN', 'AP'
                }
                
                overloaded = True
                redist_count = 0
                while overloaded and redist_count < 50:
                    overloaded = False
                    any_move_made = False
                    redist_count += 1
                    
                    for d in days:
                        cfg_temp = get_section_day_config(sec, d)
                        break_mins = sum((b_end - b_start) for b_start, b_end in cfg_temp['breaks'] + cfg_temp.get('blocked_slots', []))
                        shift_capacity = (cfg_temp['end'] - cfg_temp['start']) - break_mins
                        if cfg_temp['is_special'] and cfg_temp['extra_sub']:
                            shift_capacity -= cfg_temp['spec_dur']
                            
                        current_req = sum(cfg_temp['spec_dur'] if cfg_temp['is_special'] else sub.duration_mins for sub in dynamic_days_pools[d])
                        
                        if current_req > shift_capacity:
                            overloaded = True
                            
                            def trim_sort_key(s):
                                is_structural = 0 if s.name.upper() in _TRIM_PROTECTED else 1
                                return (is_structural, -(cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins))
                                
                            dynamic_days_pools[d].sort(key=trim_sort_key)
                            
                            moved = False
                            # Start from the end (least protected, shortest)
                            for i in range(len(dynamic_days_pools[d]) - 1, -1, -1):
                                candidate_sub = dynamic_days_pools[d][i]
                                
                                def get_slack(ad):
                                    a_cfg = get_section_day_config(sec, ad)
                                    a_cap = (a_cfg['end'] - a_cfg['start']) - sum((b_e - b_s) for b_s, b_e in a_cfg['breaks'] + a_cfg.get('blocked_slots', []))
                                    if a_cfg['is_special'] and a_cfg['extra_sub']:
                                        a_cap -= a_cfg['spec_dur']
                                    a_req = sum(a_cfg['spec_dur'] if a_cfg['is_special'] else s.duration_mins for s in dynamic_days_pools[ad])
                                    return a_cap - a_req
                                
                                # Sort alternative days by maximum available slack
                                alt_days = sorted([ad for ad in days if ad != d], key=get_slack, reverse=True)
                                
                                for alt_d in alt_days:
                                    alt_cfg = get_section_day_config(sec, alt_d)
                                    alt_c_dur = alt_cfg['spec_dur'] if alt_cfg['is_special'] else candidate_sub.duration_mins
                                    
                                    # Ensure the target day has enough capacity
                                    if get_slack(alt_d) >= alt_c_dur:
                                        # Ensure no duplicate subject on the target day
                                        is_non_academic = candidate_sub.name.strip().upper() in ['HOMEROOM', 'BREAK']
                                        already_has = False
                                        if not is_non_academic:
                                            already_has = any(sub.name.strip().upper() == candidate_sub.name.strip().upper() for sub in dynamic_days_pools[alt_d])
                                        
                                        if not already_has:
                                            # Move subject
                                            dynamic_days_pools[d].pop(i)
                                            dynamic_days_pools[alt_d].append(candidate_sub)
                                            moved = True
                                            any_move_made = True
                                            break
                                if moved:
                                    break
                    
                    if overloaded and not any_move_made:
                        break
    
                for d in days:
                    cfg = get_section_day_config(sec, d)
                    daily_pool = dynamic_days_pools[d]
                    
                    pinned_slots = []
                    hard_conflict_failed = False
                    
                    if cfg['is_special'] and cfg['extra_sub']:
                        extra_obj = next((s for s in subjects if s.name.strip() == cfg['extra_sub'] and s.department == sec.department), None)
                        
                        if sec.name and sec.name.strip() in ['J34', 'J35', 'J26']:
                            print(f"DEBUG: Enrichment step for {sec.name}: cfg_extra_sub='{cfg['extra_sub']}', extra_obj_found={extra_obj is not None}")
                            
                        if extra_obj:
                            pos = settings.get(f'{sec.department.lower()}_special_position', 'first')
                            force_t = settings.get(f'{sec.department.lower()}_special_teacher', 'adviser')
                            
                            tba_t = Teacher.query.filter_by(name="TBA").first()
                            
                            if force_t == 'none':
                                target_t = tba_t
                            elif force_t == 'adviser':
                                target_t = sec.adviser if sec.adviser else tba_t
                            else:
                                target_t = Teacher.query.get(int(force_t)) if force_t.isdigit() else None
                            
                            if extra_obj.id in locked_sec_teachers_map:
                                existing_teachers = locked_sec_teachers_map[extra_obj.id]
                                if existing_teachers and target_t and existing_teachers[0].id != target_t.id and target_t.id != tba_t.id:
                                    hard_conflict_failed = True
                                    
                            if not hard_conflict_failed:
                                sec_teachers_map[extra_obj.id] = [target_t]
                                locked_sec_teachers_map[extra_obj.id] = [target_t]
                            
                            dur = cfg['spec_dur']
                            
                            # Determine actual valid pin window
                            if pos == 'first':
                                pin_start = _earliest_valid_slot(cfg['start'], dur, cfg['end'], cfg['breaks'] + cfg.get('blocked_slots', []))
                                if pin_start is None:
                                    hard_conflict_failed = True
                                else:
                                    pin_end = pin_start + dur
                                    cfg['start'] = pin_end # Truncate remaining shift
                            else:
                                pin_start = _latest_valid_slot(dur, cfg['start'], cfg['end'], cfg['breaks'] + cfg.get('blocked_slots', []))
                                if pin_start is None:
                                    hard_conflict_failed = True
                                else:
                                    pin_end = pin_start + dur
                                    cfg['end'] = pin_start # Truncate remaining shift
                                    
                            if not hard_conflict_failed:
                                slots = set(range(pin_start, pin_end, 5))
                                
                                # Hard conflict check
                                if target_t and not slots.isdisjoint(t_busy.get(target_t.id, {}).get(d, set())):
                                    hard_conflict_failed = True
                                
                                # Room check (optional if no room, but we assign room if valid)
                                r_obj = next((r for r in classrooms if r.id == sec.room_id), None) if sec.room_id else None
                                if r_obj and not slots.isdisjoint(r_busy.get(r_obj.id, {}).get(d, set())):
                                    hard_conflict_failed = True
                                
                                if not hard_conflict_failed:
                                    # Mark busy
                                    if target_t:
                                        if target_t.id not in t_busy: t_busy[target_t.id] = {dy: set() for dy in ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']}
                                        t_busy[target_t.id][d].update(slots)
                                    if r_obj:
                                        if r_obj.id not in r_busy: r_busy[r_obj.id] = {dy: set() for dy in ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']}
                                        r_busy[r_obj.id][d].update(slots)
                                        
                                    pinned_slots.append({
                                        'section_id': sec.id,
                                        'subject_id': extra_obj.id,
                                        'teacher_id': target_t.id if target_t else None,
                                        'room_id': r_obj.id if r_obj else None,
                                        'day': d,
                                        'start': min_to_time(pin_start),
                                        'end': min_to_time(pin_end),
                                        'subject_name': extra_obj.name,
                                        'is_pinned': True
                                    })
                                    
                                    # Remove from daily_pool so solver doesn't touch it
                                    if extra_obj in daily_pool:
                                        daily_pool.remove(extra_obj)
                    
                    if hard_conflict_failed:
                        local_failed.append({
                            'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level),
                            'day': d, 'reason_code': 'SPECIAL_PIN_FAILED',
                            'reason': 'System special subject pin conflict',
                            'reason_raw': 'System special subject pin conflict',
                            'subject': extra_obj.name, 'needs_mins': extra_obj.duration_mins,
                            'avail_mins': 0, 'teacher': '', 'soft_attempted': False,
                            'subject_id': extra_obj.id, 'subject_name': extra_obj.name,
                            'section_id': sec.id, 'teacher_id': None, 'room_id': None, 'is_pinned': False
                        })
                        continue # Abort this day

                    def get_scarcity(s_id):
                        return len(teachers_by_sub_gl.get(s_id, {}).get(str(sec.grade_level), []))
                    rng = random.Random(sec.id + sum(ord(c) for c in d) + 14)
                    daily_pool.sort(key=lambda s: (get_scarcity(s.id), rng.random()))
    
                    d_idx = days.index(d)
                    rem_days = days[d_idx+1:]
                    def try_spillover(sub_to_spill):
                        if not rem_days: return False
                        spill_count = getattr(sub_to_spill, 'spill_count', 0)
                        if spill_count >= 2: return False
                        sub_to_spill.spill_count = spill_count + 1
                        best_rem = min(rem_days, key=lambda x: len(dynamic_days_pools[x]))
                        dynamic_days_pools[best_rem].append(sub_to_spill)
                        return True

                    diag = {}
                    best_partial_hard = {'path': [], 'diagnostics': {}}
                    pat_hist = build_pattern_history(current_sch, sec)
                    day_res = solve_day_sequence(sec, d, cfg['start'], daily_pool, t_busy, r_busy, cfg, locked_sec_teachers_map, time.time(), diagnostics=diag, best_partial=best_partial_hard, teacher_global_demand=teacher_global_demand, pattern_history=pat_hist)
                    
                    if day_res is None:
                        SOFT_TOLERANCES = {'stay_window_grace_mins': 30, 'load_grace_mins': 40}
                        diag_soft = {}
                        best_partial_soft = {'path': [], 'diagnostics': {}}
                        day_res = solve_day_sequence(sec, d, cfg['start'], daily_pool, t_busy, r_busy, cfg, locked_sec_teachers_map, time.time(), diagnostics=diag_soft, soft_tolerances=SOFT_TOLERANCES, best_partial=best_partial_soft, teacher_global_demand=teacher_global_demand, pattern_history=pat_hist)
                        
                        if day_res is None:
                            if len(best_partial_soft['path']) > len(best_partial_hard['path']):
                                chosen_partial = best_partial_soft
                            else:
                                chosen_partial = best_partial_hard
                                
                            if chosen_partial['path']:
                                day_res = chosen_partial['path']
                                placed_sub_ids = {s['subject_id'] for s in day_res}
                                for sub in [sub for sub in daily_pool if sub.id not in placed_sub_ids]:
                                    if not try_spillover(sub):
                                        if diagnostic_mode:
                                            raw_reason = chosen_partial['diagnostics'].get('classification', 'Unknown failure')
                                            reason_mapped = 'UNRESOLVED_CONFLICT'
                                            if 'forward check' in raw_reason.lower(): reason_mapped = 'FORWARD_CHECK_PRUNE'
                                            elif 'teacher failure: load utilization' in raw_reason.lower(): reason_mapped = 'OVERLOADED'
                                            elif 'teacher' in raw_reason.lower() or 'load/stay' in raw_reason.lower(): reason_mapped = 'TEACHER_EXHAUSTED'
                                            elif 'room' in raw_reason.lower(): reason_mapped = 'ROOM_UNAVAILABLE'
                                            elif 'saturation' in raw_reason.lower() or 'zero-slack' in raw_reason.lower(): reason_mapped = 'ZERO_SLACK'
                                            elif 'overload' in raw_reason.lower() or 'unavailable' in raw_reason.lower(): reason_mapped = 'OVERCAPACITY_WARNING'
                                            elif 'timeout' in raw_reason.lower(): reason_mapped = 'TIMEOUT'
                                            local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': chosen_partial['diagnostics'].get('classification', raw_reason), 'subject': sub.name, 'needs_mins': chosen_partial['diagnostics'].get('required_duration', ''), 'avail_mins': chosen_partial['diagnostics'].get('remaining_shift_cap', ''), 'teacher': chosen_partial['diagnostics'].get('teacher', ''), 'soft_attempted': True, 'subject_id': sub.id, 'subject_name': sub.name, 'section_id': sec.id, 'teacher_id': None, 'room_id': None, 'is_pinned': False})
                                for placement in day_res:
                                    start_min, end_min = time_to_min(placement['start']), time_to_min(placement['end'])
                                    slots = set(range(start_min, end_min, 5))
                                    t_busy[placement['teacher_id']][d].update(slots)
                                    r_busy[placement['room_id']][d].update(slots)
                            else:
                                for sub in daily_pool:
                                    if not try_spillover(sub):
                                        raw_reason = diag_soft.get('classification', diag.get('classification', 'Unknown failure'))
                                        reason_mapped = "UNRESOLVED_CONFLICT"
                                        if 'forward check' in raw_reason.lower(): reason_mapped = 'FORWARD_CHECK_PRUNE'
                                        elif 'teacher failure: load utilization' in raw_reason.lower(): reason_mapped = 'OVERLOADED'
                                        elif 'teacher' in raw_reason.lower() or 'load/stay' in raw_reason.lower(): reason_mapped = 'TEACHER_EXHAUSTED'
                                        elif 'room' in raw_reason.lower(): reason_mapped = 'ROOM_UNAVAILABLE'
                                        elif 'saturation' in raw_reason.lower() or 'zero-slack' in raw_reason.lower(): reason_mapped = 'ZERO_SLACK'
                                        elif 'overload' in raw_reason.lower() or 'unavailable' in raw_reason.lower(): reason_mapped = 'OVERCAPACITY_WARNING'
                                        elif 'timeout' in raw_reason.lower(): reason_mapped = 'TIMEOUT'
                                        local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': diag_soft.get('classification', diag.get('classification', raw_reason)), 'subject': diag_soft.get('subject', diag.get('subject', '')), 'needs_mins': diag_soft.get('required_duration', diag.get('required_duration', '')), 'avail_mins': diag_soft.get('remaining_shift_cap', diag.get('remaining_shift_cap', '')), 'teacher': diag_soft.get('teacher', diag.get('teacher', '')), 'soft_attempted': True, 'subject_id': sub.id, 'subject_name': sub.name, 'section_id': sec.id, 'teacher_id': None, 'room_id': None, 'is_pinned': False})
                                day_res = []
                                
                    # --- SINGLE MERGE STEP FOR PINNED SLOTS ---
                    if pinned_slots:
                        if day_res is None:
                            day_res = []
                        # Prevent duplicate overlapping slots
                        existing_starts = {p['start'] for p in day_res}
                        clean_pinned = [p for p in pinned_slots if p['start'] not in existing_starts]
                        
                        if pos == 'first':
                            day_res = clean_pinned + day_res
                        else:
                            day_res = day_res + clean_pinned
                            
                        day_res.sort(key=lambda x: time_to_min(x['start']))
                    
                    # FINAL VALIDATION (MANDATORY)
                    if day_res is not None:
                        seen_subjects = {
                            p.get('subject_id')
                            for p in current_sch
                            if p.get('day') == d
                            and p.get('section_id') == sec.id
                            and p.get('subject_id') is not None
                        }
                        clean_day_res = []
                        
                        for p in day_res:
                            s_id = p['subject_id']
                            s_name = next((s.name for s in sec_subs if s.id == s_id), "")
                            if not s_name:
                                s_name = p.get('subject_name', '')
                            s_name = s_name.strip().upper()
                            
                            is_dup = False
                            if s_name and s_name not in ['HOMEROOM', 'BREAK']:
                                if s_id in seen_subjects:
                                    is_dup = True
                                else:
                                    seen_subjects.add(s_id)
                            
                            if is_dup:
                                # Targeted rollback for local repair
                                start_min, end_min = time_to_min(p['start']), time_to_min(p['end'])
                                slots = set(range(start_min, end_min, 5))
                                if p.get('teacher_id') is not None:
                                    t_busy[p['teacher_id']][d].difference_update(slots)
                                if p.get('room_id') is not None:
                                    r_busy[p['room_id']][d].difference_update(slots)
                                    
                                # Spillover the duplicate
                                sub_obj = next((s for s in sec_subs if s.id == s_id), None)
                                spilled = False
                                if sub_obj:
                                    spilled = try_spillover(sub_obj)
                                
                                if not spilled:
                                    local_failed.append({
                                        'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level),
                                        'day': d, 'reason_code': 'DUPLICATE_SUBJECT',
                                        'reason': f"Validation failed: Subject '{s_name}' appeared more than once on {d}.",
                                        'reason_raw': 'Mandatory final validation rejected the placement due to duplication',
                                        'subject': s_name, 'needs_mins': 0, 'avail_mins': 0, 'soft_attempted': True,
                                        'subject_id': sub_obj.id if sub_obj else None, 'subject_name': s_name,
                                        'section_id': sec.id, 'teacher_id': None, 'room_id': None, 'is_pinned': False
                                    })
                            else:
                                clean_day_res.append(p)
                                
                        day_res = clean_day_res

                    if day_res is not None:
                        for p in day_res:
                            if p.get('section_id') == 28 and p.get('subject_id') in (19, 27):
                                c_count = sum(1 for cp in current_sch if cp.get('section_id') == 28 and cp.get('subject_id') == p['subject_id'] and cp.get('day') == d)
                                print(f"[AUDIT] FINAL VALIDATION (Line 2234) appending {p.get('subject_name')} (ID {p.get('subject_id')}) on {d} {p['start']}. current_sch already has {c_count} on this day. current_sch len before: {len(current_sch)}")
                        current_sch.extend(day_res)
                        if getattr(sec, 'name', '') == 'J34' and d == 'Friday':
                            print(f"J34 Friday pass 1 day_res length: {len(day_res)}")
                            for p in day_res: print("  ", p.get('subject_name', ''), p['start'])

                # --- END OF DAY LOOPS FOR ATTEMPT ---
                teacher_failed_subs = [r['subject'] for r in local_failed if r.get('reason_code') in ('TEACHER_EXHAUSTED', 'UNRESOLVED_CONFLICT', 'FORWARD_CHECK_PRUNE', 'DUPLICATE_SUBJECT')]
                
                can_retry = False
                if teacher_failed_subs:
                    for s in sec_subs:
                        if s.name in teacher_failed_subs:
                            if locked_teacher_idx[s.id] + 1 < len(sec_teachers_map[s.id]):
                                locked_teacher_idx[s.id] += 1
                                can_retry = True
                
                if can_retry:
                    t_busy = {t_id: {d: set(backup_t_busy[t_id][d]) for d in days} for t_id in backup_t_busy}
                    r_busy = {r_id: {d: set(backup_r_busy[r_id][d]) for d in days} for r_id in backup_r_busy}
                    current_sch = list(backup_sch)
                    current_failed = list(backup_failed)
                    continue
                
                
                # If no retry possible, accept the failures and break
                current_failed.extend(local_failed)
                break

            # --- GLOBAL REBALANCING PASS ---
            missing_subs = []
            for s in valid_sec_subs:
                req = getattr(s, 'meetings_per_week', 0)
                if req == 0: continue
                actual = sum(1 for p in current_sch if p['subject_id'] == s.id and p.get('section_id') == sec.id)
                if actual < req: missing_subs.extend([s] * (req - actual))
            if missing_subs:
                swap_history = set()
                def priority_score(sub):
                    cat = (getattr(sub, 'category', None) or '').upper()
                    name = getattr(sub, 'name', '').upper()
                    if 'TLE' in name or cat == 'TLE': return 1
                    if cat == 'ELECTIVE': return 2
                    return 0 # Core
                missing_subs.sort(key=priority_score)
            
                def find_gap(day, duration, t_list, r_list):
                    cfg = get_section_day_config(sec, day)
                    day_placements = sorted([p for p in current_sch if p['day'] == day and p.get('section_id') == sec.id], key=lambda x: time_to_min(x['start']))
                    blocked = []
                    for b in cfg['breaks']: blocked.append(b)
                    if 'blocked_slots' in cfg: blocked.extend(cfg['blocked_slots'])
                    for p in day_placements: blocked.append((time_to_min(p['start']), time_to_min(p['end'])))
                    blocked.sort()
                    merged = []
                    for b in blocked:
                        if not merged: merged.append(list(b))
                        else:
                            if b[0] <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b[1])
                            else: merged.append(list(b))
                    d_start = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
                    d_end = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
                    curr_time = d_start
                    gaps = []
                    for b in merged:
                        if b[0] - curr_time >= duration: gaps.append((curr_time, b[0]))
                        curr_time = max(curr_time, b[1])
                    if d_end - curr_time >= duration: gaps.append((curr_time, d_end))
                    for g_start, g_end in gaps:
                        for s_time in range(g_start, g_end - duration + 1, 5):
                            e_time = s_time + duration
                            slots = set(range(s_time, e_time, 5))
                            for t in t_list:
                                if slots.isdisjoint(t_busy.get(t.id, {}).get(day, set())):
                                    # Validate teacher stay and load limits including this candidate placement
                                    is_valid, _ = validate_teacher_placement(
                                        t, day, s_time, duration, t_busy.get(t.id, {}).get(day, set()),
                                        check_db=True, ignore_db_state=ignore_db_state,
                                        soft_tolerances={'load_grace_mins': 40, 'stay_window_grace_mins': 30}
                                    )
                                    if not is_valid:
                                        continue
                                    for r in r_list:
                                        if slots.isdisjoint(r_busy.get(r.id, {}).get(day, set())):
                                            if check_resource_availability(r.id, day, min_to_time(s_time), 'room', min_to_time(e_time), ignore_db=ignore_db_state):
                                                return s_time, e_time, t.id, r.id
                    return None

                for m_sub in missing_subs:
                    placed = False
                    m_days = {p['day'] for p in current_sch if p['subject_id'] == m_sub.id and p.get('section_id') == sec.id}
                    avail_days = [d for d in days if d not in m_days]
                    m_locked_t_id = next((p.get('teacher_id') for p in current_sch if p['subject_id'] == m_sub.id and p.get('section_id') == sec.id and p.get('teacher_id') is not None), None)
                    if m_locked_t_id:
                        t_list = [t for t in sec_teachers_map.get(m_sub.id, []) if t.id == m_locked_t_id]
                    else:
                        t_list = sec_teachers_map.get(m_sub.id, [])
                    c_rooms = classrooms
                    if getattr(m_sub, 'requires_lab', False) and getattr(m_sub, 'lab_room_id', None):
                        c_rooms = [r for r in classrooms if r.id == m_sub.lab_room_id]
                    elif sec.room_id:
                        c_rooms = [r for r in classrooms if r.id == sec.room_id]
                
                    for day in avail_days:
                        gap = find_gap(day, m_sub.duration_mins, t_list, c_rooms)
                        if gap:
                            s_m, e_m, t_m, r_m = gap
                            current_sch.append({'section_id': sec.id, 'subject_id': m_sub.id, 'subject_name': m_sub.name, 'teacher_id': t_m, 'room_id': r_m, 'day': day, 'start': min_to_time(s_m), 'end': min_to_time(e_m), 'is_pinned': False})
                            m_slots = set(range(s_m, e_m, 5))
                            if t_m: t_busy.setdefault(t_m, {}).setdefault(day, set()).update(m_slots)
                            if r_m: r_busy.setdefault(r_m, {}).setdefault(day, set()).update(m_slots)
                            placed = True
                            break
                        
                    if placed: continue
                
                    for day in avail_days:
                        if placed: break
                        candidates = [p for p in current_sch if p['day'] == day and p.get('section_id') == sec.id and p['subject_name'] not in ['HOMEROOM', 'BREAK'] and not p.get('is_pinned', False)]
                        def cand_prio(p):
                            c_sub = next((s for s in valid_sec_subs if s.id == p['subject_id']), None)
                            return -priority_score(c_sub) if c_sub else 0
                        candidates.sort(key=cand_prio, reverse=True)
                    
                        for cand_p in candidates:
                            placed = False
                            cand_sub = next((s for s in valid_sec_subs if s.id == cand_p['subject_id']), None)
                            if not cand_sub: continue
                            swap_key = (m_sub.id, cand_sub.id, day)
                            if swap_key in swap_history: continue
                        
                            current_sch.remove(cand_p)
                            c_s, c_e = time_to_min(cand_p['start']), time_to_min(cand_p['end'])
                            c_slots = set(range(c_s, c_e, 5))
                            if cand_p.get('teacher_id'): t_busy[cand_p['teacher_id']][day].difference_update(c_slots)
                            if cand_p.get('room_id'): r_busy[cand_p['room_id']][day].difference_update(c_slots)
                        
                            gap_m = find_gap(day, m_sub.duration_mins, t_list, c_rooms)
                            if gap_m:
                                c_m_days = {p['day'] for p in current_sch if p['subject_id'] == cand_sub.id and p.get('section_id') == sec.id}
                                c_avail = [d for d in days if d not in c_m_days and d != day]
                                c_locked_t_id = next((p.get('teacher_id') for p in current_sch if p['subject_id'] == cand_sub.id and p.get('section_id') == sec.id and p.get('teacher_id') is not None), None)
                                if c_locked_t_id:
                                    c_teachers = [t for t in sec_teachers_map.get(cand_sub.id, []) if t.id == c_locked_t_id]
                                else:
                                    c_teachers = sec_teachers_map.get(cand_sub.id, [])
                                c_rooms_cand = classrooms
                                if getattr(cand_sub, 'requires_lab', False) and getattr(cand_sub, 'lab_room_id', None):
                                    c_rooms_cand = [r for r in classrooms if r.id == cand_sub.lab_room_id]
                                elif sec.room_id:
                                    c_rooms_cand = [r for r in classrooms if r.id == sec.room_id]
                            
                                c_placed_day = False
                                for c_d in c_avail:
                                    gap_c = find_gap(c_d, cand_sub.duration_mins, c_teachers, c_rooms_cand)
                                    if gap_c:
                                        s_c, e_c, t_c_id, r_c_id = gap_c
                                        swap_history.add(swap_key)
                                        s_m, e_m, t_m, r_m = gap_m
                                    
                                        current_sch.append({'section_id': sec.id, 'subject_id': m_sub.id, 'subject_name': m_sub.name, 'teacher_id': t_m, 'room_id': r_m, 'day': day, 'start': min_to_time(s_m), 'end': min_to_time(e_m), 'is_pinned': False})
                                        log_audit('try_spillover_append_m_sub', 'Phase 2', sec.id, m_sub.id, day, s_m, e_m, t_m, len(current_sch))
                                        m_slots = set(range(s_m, e_m, 5))
                                        if t_m: t_busy.setdefault(t_m, {}).setdefault(day, set()).update(m_slots)
                                        if r_m: r_busy.setdefault(r_m, {}).setdefault(day, set()).update(m_slots)
                                    
                                        current_sch.append({'section_id': sec.id, 'subject_id': cand_sub.id, 'subject_name': cand_sub.name, 'teacher_id': t_c_id, 'room_id': r_c_id, 'day': c_d, 'start': min_to_time(s_c), 'end': min_to_time(e_c), 'is_pinned': cand_p.get('is_pinned', False)})
                                        log_audit('try_spillover_append_cand_sub', 'Phase 2', sec.id, cand_sub.id, c_d, s_c, e_c, t_c_id, len(current_sch))
                                        c_slots_new = set(range(s_c, e_c, 5))
                                        if t_c_id: t_busy.setdefault(t_c_id, {}).setdefault(c_d, set()).update(c_slots_new)
                                        if r_c_id: r_busy.setdefault(r_c_id, {}).setdefault(c_d, set()).update(c_slots_new)
                                        placed = True
                                        c_placed_day = True
                                        break
                                
                            if not placed:
                                current_sch.append(cand_p)
                                if cand_p.get('teacher_id'): t_busy[cand_p['teacher_id']][day].update(c_slots)
                                if cand_p.get('room_id'): r_busy[cand_p['room_id']][day].update(c_slots)
                            else:
                                break
            
                # Clean up resolved items
                final_missing = []
                for s in valid_sec_subs:
                    req = getattr(s, 'meetings_per_week', 0)
                    actual = sum(1 for p in current_sch if p['subject_id'] == s.id and p.get('section_id') == sec.id)
                    if actual < req: final_missing.append(s.name)
                current_failed = [f for f in current_failed if f.get('subject') in final_missing]


        if enable_reallocation_repair:
            # Reconstruct true failed sessions since current_failed is artificially truncated by a baseline bug
            true_failed = []
            for t_sec in target_sections:
                s_subs = [s for s in subjects if str(t_sec.grade_level) in str(s.grade_level).split(',')]
                for m_sub in s_subs:
                    req = getattr(m_sub, 'meetings_per_week', 0)
                    if req == 0: continue
                    actual = sum(1 for p in current_sch if p['subject_id'] == m_sub.id and p.get('section_id') == t_sec.id)
                    if actual < req:
                        for _ in range(req - actual):
                            true_failed.append({'section': t_sec.name, 'subject': m_sub.name})
                            
            if true_failed:
                print(f"\n--- PHASE 3: POST-SCHEDULING REALLOCATION REPAIR ---")
                print(f"Starting repair for {len(true_failed)} failed sessions.\n")
                
                # Helper to find gap in week
                def find_teacher_gap(m_sub, sec_id, new_t_id):
                    sec = next((s for s in target_sections if s.id == sec_id), None)
                    if not sec: return None
                    
                    c_rooms = classrooms
                    if getattr(m_sub, 'requires_lab', False) and getattr(m_sub, 'lab_room_id', None):
                        c_rooms = [r for r in classrooms if r.id == m_sub.lab_room_id]
                    elif sec.room_id:
                        c_rooms = [r for r in classrooms if r.id == sec.room_id]
                        
                    dur = m_sub.duration_mins
                    for day in days:
                        cfg = get_section_day_config(sec, day)
                        day_placements = sorted([p for p in current_sch if p['day'] == day and p.get('section_id') == sec.id], key=lambda x: time_to_min(x['start']))
                        
                        already_has = any(p.get('subject_id') == m_sub.id for p in day_placements)
                        if already_has:
                            continue
                            
                        blocked = []
                        for b in cfg['breaks']: blocked.append(b)
                        if 'blocked_slots' in cfg: blocked.extend(cfg['blocked_slots'])
                        for p in day_placements: blocked.append((time_to_min(p['start']), time_to_min(p['end'])))
                        blocked.sort()
                        merged = []
                        for b in blocked:
                            if not merged: merged.append(list(b))
                            else:
                                if b[0] <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b[1])
                                else: merged.append(list(b))
                        d_start = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
                        d_end = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
                        curr_time = d_start
                        gaps = []
                        for b in merged:
                            if b[0] - curr_time >= dur: gaps.append((curr_time, b[0]))
                            curr_time = max(curr_time, b[1])
                        if d_end - curr_time >= dur: gaps.append((curr_time, d_end))
                        
                        for g_start, g_end in gaps:
                            for s_time in range(g_start, g_end - dur + 1, 5):
                                e_time = s_time + dur
                                slots = set(range(s_time, e_time, 5))
                                
                                if slots.isdisjoint(t_busy.get(new_t_id, {}).get(day, set())):
                                    for r in c_rooms:
                                        if slots.isdisjoint(r_busy.get(r.id, {}).get(day, set())):
                                            if check_resource_availability(r.id, day, min_to_time(s_time), 'room', min_to_time(e_time), ignore_db=ignore_db_state):
                                                return s_time, e_time, day, r.id
                    return None

                repaired_count = 0
                for fail_rec in list(true_failed):
                    sec_name = fail_rec.get('section')
                    sub_name = fail_rec.get('subject')
                    if not sec_name or not sub_name: continue
                    if sub_name == 'Multiple': continue
                    
                    sec = next((s for s in target_sections if s.name == sec_name), None)
                    m_sub = next((s for s in subjects if s.name == sub_name), None)
                    if not sec or not m_sub: continue
                    
                    # Check eligibility and specializations
                    sub_cat = (getattr(m_sub, 'category', None) or '').upper()
                    if 'TLE' in sub_name.upper() or sub_cat == 'TLE': continue
                    if getattr(m_sub, 'is_pinned', False): continue
                    if sec.department == 'SHS': continue # SHS pinning logic
                    
                    eligible_t = teachers_by_sub_gl.get(m_sub.id, {}).get(str(sec.grade_level), [])
                    if not eligible_t: continue
                    
                    # Find old teacher target mapping if possible
                    old_t_id = phase1_allocation.get((sec.id, m_sub.id), None)
                    
                    best_new_t = None
                    best_gap = None
                    
                    candidates = []
                    for t in eligible_t:
                        if t.id == old_t_id: continue
                        
                        c_target = teacher_target_limits.get((t.id, m_sub.id), 0)
                        c_assigned = len(set(
                            p['section_id'] for p in current_sch
                            if p.get('teacher_id') == t.id
                            and p.get('subject_id') == m_sub.id
                            and p.get('section_id') is not None
                        ))
                        deviation = max(0, c_assigned + 1 - c_target)
                        
                        if deviation >= 2: continue # Max deviation allowed is +1 (strictly < 2)
                        
                        # Verify capacity
                        used_mins_week = sum(len(t_busy.get(t.id, {}).get(d, set())) for d in days) * 5
                        if used_mins_week + m_sub.duration_mins > (t.max_hours_per_day * 5 * 60 if getattr(t, 'max_hours_per_day', 0) > 0 else 1800):
                            continue
                            
                        gap = find_teacher_gap(m_sub, sec.id, t.id)
                        if gap:
                            s_time, e_time, day, r_id = gap
                            
                            # Verify constraints using validate_teacher_placement (enforces stay window and daily load)
                            is_valid, _ = validate_teacher_placement(
                                t, day, s_time, m_sub.duration_mins, t_busy.get(t.id, {}).get(day, set()),
                                check_db=True, ignore_db_state=ignore_db_state,
                                soft_tolerances={'load_grace_mins': 40, 'stay_window_grace_mins': 30}
                            )
                            if is_valid:
                                # Verify daily cap using original backup check
                                used_mins_day = len(t_busy.get(t.id, {}).get(day, set())) * 5
                                if used_mins_day + m_sub.duration_mins <= (t.max_hours_per_day * 60 if getattr(t, 'max_hours_per_day', 0) > 0 else 360):
                                    candidates.append((t, deviation, gap))
                                
                    if candidates:
                        candidates.sort(key=lambda x: x[1]) # Sort by lowest deviation
                        best_new_t, _, best_gap = candidates[0]
                        
                        s_time, e_time, day, r_id = best_gap
                        
                        # Apply Repair
                        current_sch.append({
                            'section_id': sec.id, 'subject_id': m_sub.id, 'subject_name': m_sub.name, 
                            'teacher_id': best_new_t.id, 'room_id': r_id, 
                            'day': day, 'start': min_to_time(s_time), 'end': min_to_time(e_time), 
                            'is_pinned': False, '_soft_penalty': 0
                        })
                        
                        slots = set(range(s_time, e_time, 5))
                        t_busy.setdefault(best_new_t.id, {}).setdefault(day, set()).update(slots)
                        r_busy.setdefault(r_id, {}).setdefault(day, set()).update(slots)
                        
                        phase1_allocation[(sec.id, m_sub.id)] = best_new_t.id
                        repaired_count += 1
                        
                        old_t_obj = next((t for t in teachers if t.id == old_t_id), None)
                        print(f"[POST-SCHEDULE REPAIR] Recovered {sec.name} {m_sub.name}")
                        print(f"  Original Teacher: {old_t_obj.name if old_t_obj else 'None'}")
                        print(f"  New Teacher: {best_new_t.name}")
                        print(f"  Gap Placed: {day} {min_to_time(s_time)} - {min_to_time(e_time)}\n")
                        
                # Update current_failed correctly
                current_failed = []
                for t_sec in target_sections:
                    s_subs = [s for s in subjects if str(t_sec.grade_level) in str(s.grade_level).split(',')]
                    for m_sub in s_subs:
                        req = getattr(m_sub, 'meetings_per_week', 0)
                        if req == 0: continue
                        actual = sum(1 for p in current_sch if p['subject_id'] == m_sub.id and p.get('section_id') == t_sec.id)
                        if actual < req:
                            for _ in range(req - actual):
                                current_failed.append({'section': t_sec.name, 'subject': m_sub.name})

        if len(current_failed) < best_failed_count:
            print(f"DEBUG: current_sch len before best_solution = {len(current_sch)}")
            best_solution, best_failed_count, best_details = current_sch, len(current_failed), list(current_failed)
            if best_failed_count == 0: break

    # --- PASS 1.5: SUBJECT-LEVEL TEACHER REASSIGNMENT ---
    # Targets subjects that failed to place all required meetings.
    # Un-schedules the entire subject, selects an alternative teacher, and attempts a full-week generation.
    if False and best_solution: # BYPASSED FOR TESTING
        p15_missing = {}
        for s in target_sections:
            for sub in subjects:
                req = getattr(sub, 'meetings_per_week', 0)
                if req == 0: continue
                actual = sum(1 for p in best_solution if p['subject_id'] == sub.id and p.get('section_id') == s.id)
                if 0 < actual < req:
                    p15_missing[(s.id, sub.id)] = (s, sub, req, actual)
                    
        for (sec_id, sub_id), (s_obj, sub_obj, req, actual) in p15_missing.items():
            backup_placements = [p for p in best_solution if p.get('section_id') == sec_id and p['subject_id'] == sub_id]
            if not backup_placements: continue
            
            orig_t_id = next((p.get('teacher_id') for p in backup_placements if p.get('teacher_id') is not None), None)
            
            # Temporarily Unschedule
            best_solution = [p for p in best_solution if not (p.get('section_id') == sec_id and p['subject_id'] == sub_id)]
            
            # Rebuild busy maps natively
            p15_t_busy = {t.id: {d: set() for d in days} for t in teachers}
            p15_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
            for p in best_solution:
                s_min, e_min = time_to_min(p.get('start', p.get('start_time'))), time_to_min(p.get('end', p.get('end_time')))
                slots = set(range(s_min, e_min, 5))
                if p.get('teacher_id') in p15_t_busy: p15_t_busy[p['teacher_id']][p['day']].update(slots)
                if p.get('room_id') in p15_r_busy: p15_r_busy[p['room_id']][p['day']].update(slots)
                
            
            def _can_teacher_fit_assignment(teacher_id, section_id, subject_id):
                t_obj = next((t for t in teachers if t.id == teacher_id), None)
                if not t_obj: return False, []
                
                mock_locked_map = {subject_id: [t_obj]}
                cand_placements = []
                cand_t_busy = {t.id: {d: set(p15_t_busy[t.id][d]) for d in days} for t in teachers}
                cand_r_busy = {r.id: {d: set(p15_r_busy[r.id][d]) for d in days} for r in classrooms}
                
                meetings_placed = 0
                for _d in days:
                    if meetings_placed >= req: break
                    
                    cfg = get_section_day_config(s_obj, _d)
                    day_placements = sorted([p for p in best_solution + cand_placements if p['day'] == _d and p.get('section_id') == section_id], key=lambda x: time_to_min(x.get('start', x.get('start_time'))))
                    
                    blocked = []
                    for b in cfg.get('breaks', []): blocked.append(list(b))
                    if 'blocked_slots' in cfg: 
                        for b in cfg['blocked_slots']: blocked.append(list(b))
                    for p in day_placements: blocked.append([time_to_min(p.get('start', p.get('start_time'))), time_to_min(p.get('end', p.get('end_time')))])
                    blocked.sort()
                    merged = []
                    for b in blocked:
                        if not merged: merged.append(list(b))
                        else:
                            if b[0] <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b[1])
                            else: merged.append(list(b))
                            
                    d_start = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
                    d_end = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
                    curr_time = d_start
                    gaps = []
                    for b in merged:
                        if b[0] - curr_time >= getattr(sub_obj, 'minutes_per_meeting', 50): gaps.append((curr_time, b[0]))
                        curr_time = max(curr_time, b[1])
                    if d_end - curr_time >= getattr(sub_obj, 'minutes_per_meeting', 50): gaps.append((curr_time, d_end))
                    
                    day_res = []
                    for g_start, g_end in gaps:
                        pat_hist = build_pattern_history(best_solution, s_obj)
                        day_res = solve_day_sequence(s_obj, _d, g_start, [sub_obj], cand_t_busy, cand_r_busy, cfg, mock_locked_map, time.time(), pattern_history=pat_hist)
                        if day_res: break
                        
                    if day_res:
                        cand_placements.extend(day_res)
                        meetings_placed += len(day_res)
                        for p in day_res:
                            slots = set(range(time_to_min(p['start']), time_to_min(p['end']), 5))
                            if p.get('teacher_id'): cand_t_busy[p['teacher_id']][_d].update(slots)
                            if p.get('room_id'): cand_r_busy[p['room_id']][_d].update(slots)
                
                return (meetings_placed == req), cand_placements, t_obj

            success = False
            new_placements = []
            fallback_used = None
            
            # --- TIER 1: ORIGINAL TEACHER CHECK ---
            if orig_t_id:
                orig_fits, orig_placements, orig_t_obj = _can_teacher_fit_assignment(orig_t_id, sec_id, sub_id)
                if orig_fits:
                    success = True
                    new_placements = orig_placements
                    fallback_used = orig_t_obj
                    _logged_tq_diag.add(f"ORIGINAL_TEACHER_CONFIRMED_VALID_SLOT_{sec_id}_{sub_id}")
                    # Keep original teacher
                else:
                    _logged_tq_diag.add(f"ORIGINAL_TEACHER_FAILED_AFTER_EXHAUSTIVE_SEARCH_{sec_id}_{sub_id}")
                    
            # --- TIER 2: CONTROLLED REASSIGNMENT ---
            if not success:
                _logged_tq_diag.add(f"CONTROLLED_REASSIGNMENT_TRIGGERED_{sec_id}_{sub_id}")
                eligible = apply_adviser_rule(teachers_by_sub_gl.get(sub_id, {}).get(str(s_obj.grade_level), []), s_obj)
                eligible = [t for t in eligible if t.id != orig_t_id]

                def _p15_teacher_rank(t):
                    target_penalty = 0
                    target = teacher_target_limits.get((t.id, sub_id))
                    if target is not None:
                        current_assigned = len(set(p['section_id'] for p in best_solution if p.get('teacher_id') == t.id and p.get('subject_id') == sub_id))
                        target_penalty = (current_assigned - target) * 60
                    return sum(len(p15_t_busy[t.id][d]) for d in days) * 5 + (0 if gl_match(str(s_obj.grade_level), t.grade_levels) else 100000) + target_penalty
                
                eligible.sort(key=_p15_teacher_rank)
                
                for fallback_t in eligible:
                    fits, placements, t_obj = _can_teacher_fit_assignment(fallback_t.id, sec_id, sub_id)
                    if fits:
                        success = True
                        new_placements = placements
                        fallback_used = t_obj
                        break
                        
            if success:
                best_solution = best_solution + new_placements
                best_details = [r for r in best_details if not (isinstance(r, dict) and r.get('section') == s_obj.name and r.get('subject') == sub_obj.name)]
                best_failed_count = len(best_details)
                
                old_t_name = next((t.name for t in teachers if t.id == orig_t_id), str(orig_t_id))
                print(f"\nSOFT RECOVERY")
                print(f"Subject: {sub_obj.name}")
                print(f"Section: {s_obj.name}")
                print(f"Original Teacher: {old_t_name}")
                print(f"Replacement Teacher: {fallback_used.name}")
                print(f"Recovered Meetings: {req}/{req}")
            else:
                # Rollback
                best_solution = best_solution + backup_placements

    # --- SECOND-PASS RETRY: Last-Section Ordering Artifact Fix ---
    # Sections evaluated last in the hierarchy absorb residual slot fragmentation
    # from earlier sections, causing TEACHER_EXHAUSTED even when teachers still have
    # free capacity. This pass re-evaluates those sections with a fresh global state.
    # Expanded retry scope: ordering artifacts (TEACHER_EXHAUSTED) AND FC/unresolved
    # failures are both eligible for same-day retry with fresh global busy state.
    RETRYABLE_CODES = {'TEACHER_EXHAUSTED', 'FORWARD_CHECK_PRUNE', 'UNRESOLVED_CONFLICT'}
    teacher_exhausted_fails = [
        r for r in best_details
        if isinstance(r, dict) and r.get('reason_code') in RETRYABLE_CODES
    ]
    if teacher_exhausted_fails and best_solution:
        # Reconstruct accurate global t_busy / r_busy from the committed best_solution
        retry_t_busy = {t.id: {d: set() for d in days} for t in teachers}
        retry_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        for placement in best_solution:
            s_min = time_to_min(placement['start'])
            e_min = time_to_min(placement['end'])
            slots  = set(range(s_min, e_min, 5))
            # Guard: teacher/room may have been filtered by filter_incomplete; skip unknown IDs
            t_id = placement.get('teacher_id')
            r_id = placement.get('room_id')
            if t_id is not None and t_id in retry_t_busy:
                retry_t_busy[t_id][placement['day']].update(slots)
            if r_id is not None and r_id in retry_r_busy:
                retry_r_busy[r_id][placement['day']].update(slots)

        # Group failures by (section_name, day) so we can retry whole days at once
        from collections import defaultdict as _dd
        retry_groups = _dd(list)  # (sec_name, day) -> [subject_name, ...]
        for r in teacher_exhausted_fails:
            retry_groups[(r['section'], r['day'])].append(r['subject'])

        newly_placed   = []
        still_failed   = []

        for (sec_name, day), sub_names in retry_groups.items():
            sec_obj = next((s for s in target_sections if s.name == sec_name), None)
            if not sec_obj:
                still_failed.extend([r for r in teacher_exhausted_fails
                                      if r['section'] == sec_name and r['day'] == day])
                continue

            cfg = get_section_day_config(sec_obj, day)

            # Build teacher map for this section, re-sorted by current global load
            retry_sec_teachers_map = {}
            for sub_obj in subjects:
                if sub_obj is None: continue
                if sub_obj.name not in sub_names:
                    continue
                
                _retry_locked_t_id = next((p.get('teacher_id') for p in best_solution if p['subject_id'] == sub_obj.id and p.get('section_id') == sec_obj.id and p.get('teacher_id') is not None), None)
                eligible = apply_adviser_rule(teachers_by_sub_gl.get(sub_obj.id, {}).get(str(sec_obj.grade_level), []), sec_obj)
                if _retry_locked_t_id:
                    eligible = [t for t in eligible if t.id == _retry_locked_t_id]
                    
                if eligible:
                    # --- NEW CONTROLLED REASSIGNMENT ---
                    def _retry_teacher_rank(t):
                        eligibility_penalty = 0 if gl_match(str(sec_obj.grade_level), t.grade_levels) else 1
                        
                        busy_slots = sum(len(retry_t_busy[t.id][d]) for d in days)
                        # We don't use unassigned_mandatory anymore because phase1 handled it, but we can preserve it
                        future_mandatory = unassigned_mandatory_slots.get(t.id, 0)
                        
                        required_slots = (sub_obj.duration_mins * sub_obj.meetings_per_week) // 5
                        remaining_capacity = 480 - busy_slots - future_mandatory
                        capacity_penalty = 0 if remaining_capacity >= required_slots else 1
                        
                        # Controlled Target Pressure Check (based on allocation, not dynamic sch)
                        target = teacher_target_limits.get((t.id, sub_obj.id), 0)
                        # How many did Phase 1 allocate them?
                        allocated_count = len([k for k, v in phase1_allocation.items() if v == t.id and k[1] == sub_obj.id])
                        # How many are currently actually assigned in the schedule?
                        current_assigned = len(set(p['section_id'] for p in current_sch if p.get('teacher_id') == t.id and p.get('subject_id') == sub_obj.id))
                        
                        # Deficit: positive if they need more sections to hit target
                        target_deficit = max(0, target - current_assigned)
                        # Penalty for exceeding target
                        over_target_penalty = 1 if current_assigned >= target else 0
                        
                        tie_breaker = t.id / 100000.0
                        
                        return (
                            eligibility_penalty,
                            capacity_penalty,
                            over_target_penalty,   # prioritize those under target
                            -target_deficit,       # prioritize those with highest deficit
                            -remaining_capacity,   # prioritize those with more remaining capacity
                            tie_breaker
                        )
                    retry_sec_teachers_map[sub_obj.id] = sorted(eligible, key=_retry_teacher_rank)
                else:
                    retry_sec_teachers_map[sub_obj.id] = []

            # Build the pool of failed subjects for this day
            retry_pool = [sub_obj for sub_obj in subjects if sub_obj.name in sub_names and sub_obj.id in retry_sec_teachers_map]

            if not retry_pool:
                still_failed.extend([r for r in teacher_exhausted_fails
                                      if r['section'] == sec_name and r['day'] == day])
                continue

            # Advance start time past any existing placements in best_solution to prevent overlapping
            retry_start_m = cfg['start'] if isinstance(cfg['start'], int) else time_to_min(cfg['start'])
            existing_placements = [p for p in best_solution if p.get('section_id') == sec_obj.id and p.get('day') == day]
            if existing_placements:
                retry_start_m = max(retry_start_m, max(time_to_min(p['end']) for p in existing_placements))
                
            retry_diag = {}
            retry_best  = {'path': [], 'diagnostics': {}}
            pat_hist = build_pattern_history(best_solution, sec_obj)
            retry_result = solve_day_sequence(
                sec_obj, day, retry_start_m, retry_pool,
                retry_t_busy, retry_r_busy, cfg, retry_sec_teachers_map,
                time.time(), diagnostics=retry_diag, best_partial=retry_best,
                teacher_global_demand=teacher_global_demand, pattern_history=pat_hist
            )

            if retry_result is not None and len(retry_result) == len(retry_pool):
                # check for target violations
                for placement in retry_result:
                    t_id = placement.get('teacher_id')
                    s_id = placement.get('subject_id')
                    if t_id and s_id:
                        target = teacher_target_limits.get((t_id, s_id), 0)
                        current = len(set(p['section_id'] for p in current_sch if p.get('teacher_id') == t_id and p.get('subject_id') == s_id))
                        if current >= target and target > 0:
                            t_obj = next((t for t in teachers if t.id == t_id), None)
                            t_name = getattr(t_obj, 'name', str(t_id))
                            s_name = placement.get('subject_name', str(s_id))
                            excluded_trace.append({
                                'failure_type': 'Target Violation (Soft Recovery)',
                                'classification_level': 'WARNING',
                                'entity': f"Teacher {t_name}",
                                'entity_type': 'Teacher',
                                'reason': f"Forced to assign {s_name} in {sec_name} despite being at/over target ({current}/{target})",
                                'section': sec_name,
                                'subject': s_name,
                                'dept': sec_obj.department
                            })
                            
                # Full recovery — commit these placements
                for placement in retry_result:
                    s_min = time_to_min(placement['start'])
                    e_min = time_to_min(placement['end'])
                    slots  = set(range(s_min, e_min, 5))
                    t_id = placement.get('teacher_id')
                    r_id = placement.get('room_id')
                    if t_id is not None and t_id in retry_t_busy:
                        retry_t_busy[t_id][placement['day']].update(slots)
                    if r_id is not None and r_id in retry_r_busy:
                        retry_r_busy[r_id][placement['day']].update(slots)
                newly_placed.extend(retry_result)
            else:
                # Retry did not fully resolve — keep as failed
                still_failed.extend([r for r in teacher_exhausted_fails
                                      if r['section'] == sec_name and r['day'] == day])

        if newly_placed:
            # Remove any old partial placements for these retried subjects
            retried_sec_subs = {(p['section_id'], p['subject_id']) for p in newly_placed}
            best_solution = [p for p in best_solution if (p.get('section_id'), p.get('subject_id')) not in retried_sec_subs]
            best_solution = best_solution + newly_placed
            print(f"DEBUG: best_solution len after second pass = {len(best_solution)}")
            # Remove resolved entries from best_details, keep unresolved ones
            resolved_keys = {(p['section_id'], p['subject_id'], p['day']) for p in newly_placed}
            best_details  = [
                r for r in best_details
                if not (isinstance(r, dict)
                        and r.get('reason_code') in RETRYABLE_CODES
                        and (next((s.id for s in target_sections if s.name == r['section']), None),
                             next((sub.id for sub in subjects if sub.name == r['subject']), None),
                             r['day']) in resolved_keys)
            ] + still_failed
            best_failed_count = len(best_details)
            _retry_recovered = len(newly_placed)
        else:
            _retry_recovered = 0
    else:
        _retry_recovered = 0

    # --- THIRD-PASS RECOVERY: Alternate-Day Placement ---
    # Sessions that could not be placed on their originally assigned day (due to
    # ZERO_SLACK trimming or FC conflict) are tried on every other active day.
    # Days are evaluated in ascending order of current teacher load so load is
    # naturally spread. Busy maps are rebuilt atomically from the current
    # best_solution (which includes any second-pass recoveries) and updated
    # immediately on each successful placement to prevent phantom availability.
    _third_pass_recovered = 0
    THIRD_PASS_CODES = {'FORWARD_CHECK_PRUNE', 'UNRESOLVED_CONFLICT', 'PRE_EMPTIVE_ZERO_SLACK'}

    global_placed_counts = {}
    if best_solution:
        for _pl in best_solution:
            _s_id = _pl.get('section_id')
            _sub_id = _pl.get('subject_id')
            if _s_id and _sub_id:
                global_placed_counts.setdefault(_s_id, {})
                global_placed_counts[_s_id][_sub_id] = global_placed_counts[_s_id].get(_sub_id, 0) + 1

    third_pass_candidates = []
    # Collect still-unresolved FC / unresolved entries from best_details
    for _r in best_details:
        if isinstance(_r, dict) and _r.get('reason_code') in THIRD_PASS_CODES:
            _sec_obj = next((s for s in target_sections if s.name == _r['section']), None)
            _sub_obj = next((s for s in subjects if s.name == _r['subject']), None)
            if _sec_obj and _sub_obj:
                third_pass_candidates.append({
                    'sec_obj': _sec_obj, 'sub_obj': _sub_obj, 'failed_day': _r.get('day', '')
                })

    # Merge ZERO_SLACK-trimmed sessions from the deferred queue (dedup by key)
    _seen_tp = {
        (_c['sec_obj'].id, _c['sub_obj'].id, _c['failed_day'])
        for _c in third_pass_candidates
    }
    for _ds in deferred_sessions:
        _key = (_ds['sec_obj'].id, _ds['sub_obj'].id, _ds['failed_day'])
        if _key not in _seen_tp:
            third_pass_candidates.append(_ds)
            _seen_tp.add(_key)

    if third_pass_candidates and best_solution:
        # Rebuild busy maps from the current best_solution (atomic baseline).
        # This ensures second-pass placements are visible and respected.
        tp_t_busy = {t.id: {d: set() for d in days} for t in teachers}
        tp_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        for _pl in best_solution:
            _s_min = time_to_min(_pl['start'])
            _e_min = time_to_min(_pl['end'])
            _pl_slots = set(range(_s_min, _e_min, 5))
            if _pl['teacher_id'] in tp_t_busy:
                tp_t_busy[_pl['teacher_id']][_pl['day']].update(_pl_slots)
            if _pl['room_id'] in tp_r_busy:
                tp_r_busy[_pl['room_id']][_pl['day']].update(_pl_slots)

        third_pass_placements = []
        recovered_failure_keys = set()  # (sec_name, sub_name, failed_day)

        for _cand in third_pass_candidates:
            _sec_c   = _cand['sec_obj']
            _sub_c   = _cand['sub_obj']
            _fail_d  = _cand['failed_day']
            _p3_locked_t_id = next((p.get('teacher_id') for p in best_solution + third_pass_placements if p['subject_id'] == _sub_c.id and p.get('section_id') == _sec_c.id and p.get('teacher_id') is not None), None)
            _elig    = apply_adviser_rule(teachers_by_sub_gl.get(_sub_c.id, {}).get(str(_sec_c.grade_level), []), _sec_c)
            if _p3_locked_t_id:
                _elig = [t for t in _elig if t.id == _p3_locked_t_id]

            _placed  = False

            # Rank alternate days by total eligible-teacher minutes already booked
            # (ascending = most remaining capacity available)
            _alt_days = [d for d in days if d != _fail_d]
            _alt_days.sort(key=lambda _d: sum(
                len(tp_t_busy.get(t.id, {}).get(_d, set())) * 5
                for t in _elig if t is not None and t.id in tp_t_busy
            ))

            for _alt_d in _alt_days:
                _cfg_tp = get_section_day_config(_sec_c, _alt_d)
                _t_map_tp = {}
                if _elig:
                    def _tp_rank(t, _d=_alt_d):
                        _b   = len(tp_t_busy[t.id][_d]) * 5
                        _pen = 0 if gl_match(str(_sec_c.grade_level), t.grade_levels) else 100000
                        
                        target_penalty = 0
                        target = teacher_target_limits.get((t.id, _sub_c.id))
                        if target is not None:
                            current_assigned = len(set(p['section_id'] for p in best_solution if p.get('teacher_id') == t.id and p.get('subject_id') == _sub_c.id))
                            # Proportional adjustment: shift heuristic score by ~60 slots per section deviation
                            target_penalty = (current_assigned - target) * 60
                        
                        return _b + _pen + target_penalty
                    _t_map_tp[_sub_c.id] = sorted(_elig, key=_tp_rank)
                else:
                    _t_map_tp[_sub_c.id] = []

                # Advance start time past any existing placements in best_solution
                tp_start_m = _cfg_tp['start'] if isinstance(_cfg_tp['start'], int) else time_to_min(_cfg_tp['start'])
                existing_placements = [p for p in best_solution if p.get('section_id') == _sec_c.id and p.get('day') == _alt_d]
                if existing_placements:
                    tp_start_m = max(tp_start_m, max(time_to_min(p['end']) for p in existing_placements))
                
                _tp_diag  = {}
                _tp_best  = {'path': [], 'diagnostics': {}}
                pat_hist = build_pattern_history(best_solution + third_pass_placements, _sec_c)
                _tp_res   = solve_day_sequence(
                    _sec_c, _alt_d, tp_start_m, [_sub_c],
                    tp_t_busy, tp_r_busy, _cfg_tp, _t_map_tp,
                    time.time(), diagnostics=_tp_diag, best_partial=_tp_best,
                    teacher_global_demand=teacher_global_demand, pattern_history=pat_hist
                )

                if _tp_res is not None and len(_tp_res) == 1:
                    _curr_placed = global_placed_counts.get(_sec_c.id, {}).get(_sub_c.id, 0)
                    if _curr_placed >= _sub_c.meetings_per_week:
                        _placed = True
                        break # Skip this candidate, already reached limit
                        
                    _already_has = any(
                        p2.get('subject_name', '').strip().upper() == _sub_c.name.strip().upper()
                        for p2 in best_solution + third_pass_placements
                        if p2.get('section_id') == _sec_c.id and p2.get('day') == _alt_d
                    )
                    if _already_has:
                        continue # Skip this day, uniqueness violated
                    
                    # Atomic commit: update busy maps BEFORE appending placement
                    # so subsequent candidates see accurate availability.
                    _new_pl   = _tp_res[0]
                    _new_s    = time_to_min(_new_pl['start'])
                    _new_e    = time_to_min(_new_pl['end'])
                    _new_slts = set(range(_new_s, _new_e, 5))
                    tp_t_busy[_new_pl['teacher_id']][_new_pl['day']].update(_new_slts)
                    tp_r_busy[_new_pl['room_id']][_new_pl['day']].update(_new_slts)
                    third_pass_placements.append(_new_pl)
                    global_placed_counts.setdefault(_sec_c.id, {})
                    global_placed_counts[_sec_c.id][_sub_c.id] = _curr_placed + 1
                    recovered_failure_keys.add((_sec_c.name, _sub_c.name, _fail_d))
                    _third_pass_recovered += 1
                    _placed = True
                    break  # Move to next candidate

        if third_pass_placements:
            best_solution = best_solution + third_pass_placements
            print(f"DEBUG: best_solution len after third pass = {len(best_solution)}")
            # Remove recovered failure records from best_details using the
            # original (section, subject, failed_day) triple as the match key.
            best_details = [
                _r for _r in best_details
                if not (
                    isinstance(_r, dict) and
                    _r.get('reason_code') in THIRD_PASS_CODES and
                    (_r.get('section'), _r.get('subject'), _r.get('day'))
                    in recovered_failure_keys
                )
            ]
            best_failed_count = len(best_details)

    # --- FOURTH-PASS: SMART AUTO-REBALANCING ---
    rebalance_attempts = {s.id: 0 for s in target_sections} if target_sections else {}
    if best_solution and best_details:
        still_failed_after_rebalance = []
        
        # Build global maps
        tp_t_busy = {t.id: {d: set() for d in days} for t in teachers}
        tp_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        for _pl in best_solution:
            _s_min = time_to_min(_pl['start'])
            _e_min = time_to_min(_pl['end'])
            _pl_slots = set(range(_s_min, _e_min, 5))
            if _pl['teacher_id'] and _pl['teacher_id'] in tp_t_busy:
                tp_t_busy[_pl['teacher_id']][_pl['day']].update(_pl_slots)
            if _pl['room_id'] and _pl['room_id'] in tp_r_busy:
                tp_r_busy[_pl['room_id']][_pl['day']].update(_pl_slots)

        for _r in best_details:
            if not isinstance(_r, dict):
                still_failed_after_rebalance.append(_r)
                continue
                
            _sec_name = _r.get('section')
            _sub_name = _r.get('subject')
            
            _sec_obj = next((s for s in target_sections if s.name == _sec_name), None)
            _sub_obj = next((s for s in subjects if s.name == _sub_name), None)
            
            if not _sec_obj or not _sub_obj:
                still_failed_after_rebalance.append(_r)
                continue
                
            rebalance_attempts[_sec_obj.id] = rebalance_attempts.get(_sec_obj.id, 0) + 1
            if rebalance_attempts[_sec_obj.id] > 3:
                _r['reason_raw'] = f"Unplaceable: Max rebalance depth (3) exceeded for section."
                still_failed_after_rebalance.append(_r)
                continue
                
            target_priority = get_subject_priority(_sub_obj.name)
            placed_for_sec = [p for p in best_solution if p.get('section_id') == _sec_obj.id]
            
            _curr_placed = global_placed_counts.get(_sec_obj.id, {}).get(_sub_obj.id, 0)
            if _curr_placed >= _sub_obj.meetings_per_week:
                continue # Skip this rebalance attempt entirely, we don't need it
            
            swap_successful = False
            for p in placed_for_sec:
                p_sub = next((s for s in subjects if s.id == p['subject_id']), None)
                if not p_sub: continue
                
                if get_subject_priority(p_sub.name) > target_priority:
                    _s_min = time_to_min(p['start'])
                    _e_min = time_to_min(p['end'])
                    _slots = set(range(_s_min, _e_min, 5))
                    
                    if _sub_obj.duration_mins <= (_e_min - _s_min):
                        # Check same-day uniqueness BEFORE looking for teachers
                        _already_has = any(
                            p2.get('subject_name', '').strip().upper() == _sub_obj.name.strip().upper()
                            for p2 in best_solution
                            if p2.get('section_id') == _sec_obj.id and p2.get('day') == p['day'] and p2 != p
                        )
                        if _already_has:
                            continue # Skip this placement candidate, uniqueness violated
                            
                        if p['teacher_id'] and p['teacher_id'] in tp_t_busy:
                            tp_t_busy[p['teacher_id']][p['day']].difference_update(_slots)
                        if p['room_id'] and p['room_id'] in tp_r_busy:
                            tp_r_busy[p['room_id']][p['day']].difference_update(_slots)
                            
                        _p4_locked_t_id = next((pl.get('teacher_id') for pl in best_solution if pl['subject_id'] == _sub_obj.id and pl.get('section_id') == _sec_obj.id and pl.get('teacher_id') is not None), None)
                        _elig = apply_adviser_rule(teachers_by_sub_gl.get(_sub_obj.id, {}).get(str(_sec_obj.grade_level), []), _sec_obj)
                        if _p4_locked_t_id:
                            _elig = [t for t in _elig if t.id == _p4_locked_t_id]
                        valid_t = None
                        for t in _elig:
                            if _slots.isdisjoint(tp_t_busy.get(t.id, {}).get(p['day'], set())):
                                is_valid, _ = validate_teacher_placement(
                                    t, p['day'], time_to_min(p['start']), _sub_obj.duration_mins, 
                                    tp_t_busy.get(t.id, {}).get(p['day'], set()), 
                                    check_db=True, ignore_db_state=ignore_db_state, 
                                    soft_tolerances={'load_grace_mins': 40, 'stay_window_grace_mins': 30}
                                )
                                if not is_valid:
                                    print("FIFTH_PASS_GATE_REJECT")
                                    continue
                                teacher_avail = check_resource_availability(t.id, p['day'], p['start'], 'teacher', p['end'], ignore_db=ignore_db_state)
                                if teacher_avail:
                                    room_avail = True
                                    if p['room_id']:
                                        room_avail = check_resource_availability(p['room_id'], p['day'], p['start'], 'room', p['end'], ignore_db=ignore_db_state)
                                    if room_avail:
                                        valid_t = t
                                        break
                                
                        if valid_t:
                            room_avail = True
                            if p['room_id']:
                                room_avail = check_resource_availability(p['room_id'], p['day'], p['start'], 'room', ignore_db=ignore_db_state)
                            
                            if room_avail:
                                swap_successful = True
                                
                                new_pl = {
                                    'section_id': _sec_obj.id,
                                    'subject_id': _sub_obj.id,
                                    'subject_name': _sub_obj.name,
                                    'teacher_id': valid_t.id,
                                    'room_id': p['room_id'],
                                    'day': p['day'],
                                    'start': p['start'],
                                    'end': min_to_time(_s_min + _sub_obj.duration_mins),
                                    'is_pinned': False,
                                    'is_soft_break_override': False
                                }
                                best_solution.remove(p)
                                best_solution.append(new_pl)
                                
                                global_placed_counts.setdefault(_sec_obj.id, {})
                                global_placed_counts[_sec_obj.id][_sub_obj.id] = global_placed_counts[_sec_obj.id].get(_sub_obj.id, 0) + 1
                                p_sub_id = p.get('subject_id')
                                if p_sub_id:
                                    global_placed_counts[_sec_obj.id][p_sub_id] = max(0, global_placed_counts.get(_sec_obj.id, {}).get(p_sub_id, 0) - 1)
                                
                                _n_slots = set(range(_s_min, _s_min + _sub_obj.duration_mins, 5))
                                tp_t_busy[valid_t.id][p['day']].update(_n_slots)
                                if p['room_id']:
                                    tp_r_busy[p['room_id']][p['day']].update(_n_slots)
                                    
                                displaced_reason = {
                                    'section': _sec_name, 'dept': _sec_obj.department, 'grade': str(_sec_obj.grade_level),
                                    'day': p['day'], 'reason_code': 'DISPLACED_BY_REBALANCE',
                                    'reason': f"Swapped to accommodate High Priority subject {_sub_obj.name}",
                                    'reason_raw': f"Unplaceable: Source subject {_sub_obj.name} -> Displaced subject {p_sub.name} -> Final placement {p['day']} {p['start']}",
                                    'subject': p_sub.name, 'needs_mins': p_sub.duration_mins, 'avail_mins': 0, 'soft_attempted': True
                                }
                                still_failed_after_rebalance.append(displaced_reason)
                                break
                                
                        if not swap_successful:
                            if p['teacher_id'] and p['teacher_id'] in tp_t_busy:
                                tp_t_busy[p['teacher_id']][p['day']].update(_slots)
                            if p['room_id'] and p['room_id'] in tp_r_busy:
                                tp_r_busy[p['room_id']][p['day']].update(_slots)
                                
            if not swap_successful:
                _r['reason_raw'] = f"Unplaceable: No valid swap targets found to rebalance priority {target_priority}."
                still_failed_after_rebalance.append(_r)
                
        best_details = still_failed_after_rebalance
        best_failed_count = len(best_details)

    # --- FIFTH PASS: COMPLETION-FIRST MANDATORY RECOVERY ---
    # For every (section, subject) pair still under its required session count after passes
    # 1-4, attempt an exhaustive scan across all days × teachers × time windows using the
    # same constraint rules enforced by the main solver:
    #   • Teacher daily load limit  • Teacher stay-window
    #   • Section occupancy (no two subjects overlap in time for the same section)
    #   • Room conflict             • Break / blocked-slot overlap
    #   • Subject uniqueness per day (no duplicate subjects on the same day)
    #   • Adviser rule (applied via apply_adviser_rule)
    #   • DB hard-lock (via check_resource_availability)
    #   • TLE batch-locked subjects are skipped (placed globally in batch pass)
    _fifth_pass_recovered = 0
    _unresolvable = []
    fifth_pass_teacher_lock = {}

    if best_solution is not None:
        # Rebuild busy maps atomically from the post-fourth-pass best_solution
        fp_t_busy = {t.id: {d: set() for d in days} for t in teachers}
        fp_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        fp_sec_busy = {sec.id: {d: set() for d in days}
                       for sec in target_sections if sec is not None}

        for _pl in best_solution:
            _s_min = time_to_min(_pl['start'])
            _e_min = time_to_min(_pl['end'])
            _pl_slots = set(range(_s_min, _e_min, 5))
            _t_id = _pl.get('teacher_id')
            _r_id = _pl.get('room_id')
            _s_id = _pl.get('section_id')
            if _t_id is not None and _t_id in fp_t_busy:
                fp_t_busy[_t_id][_pl['day']].update(_pl_slots)
            if _r_id is not None and _r_id in fp_r_busy:
                fp_r_busy[_r_id][_pl['day']].update(_pl_slots)
            if _s_id is not None and _s_id in fp_sec_busy:
                fp_sec_busy[_s_id][_pl['day']].update(_pl_slots)

        # Baseline placed counts from best_solution (before this pass)
        fp_placed_counts = {}
        for _pl in best_solution:
            _s_id = _pl.get('section_id')
            _sub_id = _pl.get('subject_id')
            if _s_id and _sub_id:
                fp_placed_counts.setdefault(_s_id, {})
                fp_placed_counts[_s_id][_sub_id] = \
                    fp_placed_counts[_s_id].get(_sub_id, 0) + 1

        # Build recovery queue: all deficit (section, subject) pairs
        recovery_queue = []
        for _sec in target_sections:
            if _sec is None:
                continue
            for _sub in sections_requirements.get(_sec.id, []):
                # Skip TLE batch-locked subjects — placed globally in batch pass
                if getattr(_sub, 'locked_batch_id', None):
                    continue
                _dyn_placed = fp_placed_counts.get(_sec.id, {}).get(_sub.id, 0)
                _init_needed = _sub.meetings_per_week - _dyn_placed
                if _init_needed > 0:
                    _pool = len(teachers_by_sub_gl.get(
                        _sub.id, {}).get(str(_sec.grade_level), []))
                    recovery_queue.append({
                        'sec': _sec, 'sub': _sub,
                        'needed': _init_needed, 'pool_size': _pool
                    })

        # Most constrained first: fewest eligible teachers, then largest deficit
        recovery_queue.sort(key=lambda x: (x['pool_size'], -x['needed']))

        fifth_pass_placements = []

        for _item in recovery_queue:
            _sec = _item['sec']
            _sub = _item['sub']

            # Recompute needed dynamically (earlier items may have placed for same sub.id)
            _total_placed_so_far = fp_placed_counts.get(_sec.id, {}).get(_sub.id, 0) + sum(
                1 for _fp in fifth_pass_placements
                if _fp.get('section_id') == _sec.id and _fp.get('subject_id') == _sub.id
            )
            _needed = _sub.meetings_per_week - _total_placed_so_far
            if _needed <= 0:
                continue

            # VirtualSubject: requires_lab IS is_lab (set in __init__)
            _is_lab = getattr(_sub, 'requires_lab', False)
            _lab_room_id = getattr(_sub, 'lab_room_id', None)
            if _is_lab:
                if _lab_room_id:
                    _c_rooms = [r for r in classrooms if r.id == _lab_room_id]
                else:
                    _c_rooms = [r for r in classrooms
                                if r.room_type == 'Laboratory'
                                and r.building in [_sec.department, 'Both']]
            else:
                _c_rooms = ([r for r in classrooms if r.id == _sec.room_id]
                            if _sec.room_id else [])

            # Preserve Single-Teacher Ownership constraint
            _locked_t_id = next((_pl.get('teacher_id') for _pl in (best_solution + fifth_pass_placements) if _pl.get('section_id') == _sec.id and _pl.get('subject_id') == _sub.id and _pl.get('teacher_id') is not None), None)
            
            if not _locked_t_id and (_sec.id, _sub.id) in fifth_pass_teacher_lock:
                _locked_t_id = fifth_pass_teacher_lock[(_sec.id, _sub.id)]

            if _locked_t_id:
                _elig = [_t for _t in teachers if _t.id == _locked_t_id]
            else:
                # Apply adviser rule (same as main scheduler)
                _elig = apply_adviser_rule(
                    teachers_by_sub_gl.get(_sub.id, {}).get(
                        str(_sec.grade_level), []),
                    _sec
                )

            _placed_this = 0
            _sub_name_upper = _sub.name.strip().upper()
            _is_non_academic = _sub_name_upper in ['HOMEROOM', 'BREAK']

            for _day in days:
                if _placed_this >= _needed:
                    break

                # Subject uniqueness per day: same subject cannot appear twice on same day
                if not _is_non_academic:
                    _day_sub_names = {
                        p.get('subject_name', '').strip().upper()
                        for p in (best_solution + fifth_pass_placements)
                        if p.get('section_id') == _sec.id and p.get('day') == _day
                    }
                    if _sub_name_upper in _day_sub_names:
                        continue  # Subject already on this day for this section

                _cfg = get_section_day_config(_sec, _day)
                # For special days use spec_dur; otherwise use subject's duration
                _dur_eff = (_cfg['spec_dur'] if _cfg['is_special'] and _cfg['spec_dur']
                            else _sub.duration_mins)

                # Sort teachers by lightest current load on this day (LCV heuristic)
                _sorted_t = sorted(
                    [_t for _t in _elig
                     if _t is not None and _t.id in fp_t_busy],
                    key=lambda _t: len(fp_t_busy[_t.id][_day]) * 5
                )

                _placed_on_day = False
                for _t in _sorted_t:
                    if _placed_on_day:
                        break

                    # Teacher daily load check
                    _used = len(fp_t_busy[_t.id][_day]) * 5
                    if _used + _dur_eff > _t.max_hours_per_day:
                        continue

                    # Scan time windows from shift start
                    _scan = _cfg['start']

                    while _scan + _dur_eff <= _cfg['end']:
                        # Break / blocked-slot overlap check
                        _in_break = any(
                            not (_scan + _dur_eff <= b_s or _scan >= b_e)
                            for b_s, b_e in
                            _cfg['breaks'] + _cfg.get('blocked_slots', [])
                        )
                        if _in_break:
                            _scan += 5
                            continue

                        _slots = set(range(_scan, _scan + _dur_eff, 5))

                        # Teacher conflict check
                        if not _slots.isdisjoint(fp_t_busy[_t.id][_day]):
                            _scan += 5
                            continue

                        # Teacher DB hard-lock check
                        if not check_resource_availability(
                            _t.id, _day,
                            min_to_time(_scan), 'teacher',
                            min_to_time(_scan + _dur_eff),
                            ignore_db=ignore_db_state
                        ):
                            _scan += 5
                            continue

                        # Teacher stay-window check (same logic as solve_day_sequence)
                        if fp_t_busy[_t.id][_day]:
                            _f_s = min(fp_t_busy[_t.id][_day])
                            _l_e = max(fp_t_busy[_t.id][_day]) + 5
                            _span = (max(_l_e, _scan + _dur_eff)
                                     - min(_f_s, _scan))
                            if _span > _t.stay_window_hours:
                                _scan += 5
                                continue

                        # Section occupancy: prevents two subjects occupying same timeslot
                        if (_sec.id in fp_sec_busy
                                and not _slots.isdisjoint(
                                    fp_sec_busy[_sec.id][_day])):
                            _scan += 5
                            continue

                        # Room conflict check (try each eligible room)
                        _room_placed = False
                        for _r in _c_rooms:
                            if _r.id not in fp_r_busy:
                                continue
                            if not _slots.isdisjoint(fp_r_busy[_r.id][_day]):
                                continue
                            if not check_resource_availability(
                                _r.id, _day,
                                min_to_time(_scan), 'room',
                                min_to_time(_scan + _dur_eff),
                                ignore_db=ignore_db_state
                            ):
                                continue

                            # All constraints satisfied — commit this placement
                            fp_t_busy[_t.id][_day].update(_slots)
                            fp_r_busy[_r.id][_day].update(_slots)
                            if _sec.id in fp_sec_busy:
                                fp_sec_busy[_sec.id][_day].update(_slots)
                                
                            fifth_pass_teacher_lock[(_sec.id, _sub.id)] = _t.id
                            _elig = [_t] # Restrict eligibility for subsequent loops for this item

                            fifth_pass_placements.append({
                                'section_id': _sec.id,
                                'subject_id': _sub.id,
                                'subject_name': _sub.name,
                                'teacher_id': _t.id,
                                'room_id': _r.id,
                                'day': _day,
                                'start': min_to_time(_scan),
                                'end': min_to_time(_scan + _dur_eff),
                                'is_pinned': False,
                                'is_soft_break_override': False,
                            })
                            _placed_this += 1
                            _fifth_pass_recovered += 1
                            _placed_on_day = True
                            _room_placed = True
                            break  # Move to next day

                        if _room_placed:
                            _placed_on_day = True
                            break  # Found a valid room; stop scanning teachers

                        _scan += 5  # Advance only if no room found at this slot

            # After trying all days, record any still-unresolvable deficit
            _total_placed_final = fp_placed_counts.get(_sec.id, {}).get(_sub.id, 0) + sum(
                1 for _fp in fifth_pass_placements
                if _fp.get('section_id') == _sec.id and _fp.get('subject_id') == _sub.id
            )
            _still_missing = _sub.meetings_per_week - _total_placed_final
            if _still_missing > 0:
                # --- VERIFICATION CHECK ---
                # Check if this deficit is truly impossible or algorithmically abandoned
                _valid_placements_found = []
                _fail_counts = {
                    't_max_hrs': 0,
                    't_busy': 0,
                    't_stay_win': 0,
                    'sec_busy': 0,
                    'r_busy': 0,
                    'shift_overlap': 0,
                    'no_eligible_teacher': 0
                }
                
                if not _elig:
                    _fail_counts['no_eligible_teacher'] = 1

                for _d in days:
                    _cfg = get_section_day_config(_sec, _d)
                    _dur_eff = (_cfg['spec_dur'] if _cfg['is_special'] and _cfg['spec_dur'] else _sub.duration_mins)
                    
                    if not _is_non_academic:
                        _day_sub_names = {
                            p.get('subject_name', '').strip().upper()
                            for p in (best_solution + fifth_pass_placements)
                            if p.get('section_id') == _sec.id and p.get('day') == _d
                        }
                        if _sub_name_upper in _day_sub_names:
                            continue
                            
                    for _t in _elig:
                        if _t is None or _t.id not in fp_t_busy: continue
                        _used = len(fp_t_busy[_t.id][_d]) * 5
                        if _used + _dur_eff > _t.max_hours_per_day:
                            _fail_counts['t_max_hrs'] += 1
                            continue
                            
                        _scan = _cfg['start']
                        while _scan + _dur_eff <= _cfg['end']:
                            _in_break = any(
                                not (_scan + _dur_eff <= b_s or _scan >= b_e)
                                for b_s, b_e in _cfg['breaks'] + _cfg.get('blocked_slots', [])
                            )
                            if _in_break:
                                _fail_counts['shift_overlap'] += 1
                                _scan += 5
                                continue
                                
                            _slots = set(range(_scan, _scan + _dur_eff, 5))
                            if not _slots.isdisjoint(fp_t_busy[_t.id][_d]):
                                _fail_counts['t_busy'] += 1
                                _scan += 5
                                continue
                                
                            if fp_t_busy[_t.id][_d]:
                                _f_s = min(fp_t_busy[_t.id][_d])
                                _l_e = max(fp_t_busy[_t.id][_d]) + 5
                                _span = max(_l_e, _scan + _dur_eff) - min(_f_s, _scan)
                                if _span > _t.stay_window_hours:
                                    _fail_counts['t_stay_win'] += 1
                                    _scan += 5
                                    continue
                                    
                            if _sec.id in fp_sec_busy and not _slots.isdisjoint(fp_sec_busy[_sec.id][_d]):
                                _fail_counts['sec_busy'] += 1
                                _scan += 5
                                continue
                                
                            r_valid = False
                            for _r in _c_rooms:
                                if _r.id not in fp_r_busy: continue
                                if not _slots.isdisjoint(fp_r_busy[_r.id][_d]): continue
                                r_valid = True
                                
                                # It's a valid placement!
                                _valid_placements_found.append({
                                    'day': _d, 'start': min_to_time(_scan), 'end': min_to_time(_scan + _dur_eff),
                                    'teacher': _t.name, 'room': _r.name
                                })
                            
                            if not r_valid and _c_rooms:
                                _fail_counts['r_busy'] += 1
                                
                            _scan += 5
                            
                _reason_str = ""
                _reason_code_out = 'UNKNOWN_CONSTRAINT_CONFLICT'
                _suggestions = []
                
                if _valid_placements_found:
                    _reason_code_out = 'DIRECTLY_REPAIRABLE'
                    _reason_str = "DIRECTLY REPAIRABLE. A valid empty timeslot exists for direct placement."
                    _suggestions.append("DIRECTLY REPAIRABLE. An empty slot is available; no displacements needed.")
                else:
                    # Stage 2: Bounded Relocation Feasibility Check
                    t_diag_start = time.perf_counter()
                    rooms_by_sec = {s.id: s.room_id for s in target_sections if s}
                    subjects_by_id = {sub.id: sub for sub in subjects}
                    teachers_by_id = {t.id: t for t in teachers if t}
                    sections_by_id = {s.id: s for s in target_sections if s}
                    
                    def validate_diag_state(state):
                        teacher_slots = collections.defaultdict(list)
                        section_slots = collections.defaultdict(list)
                        room_slots = collections.defaultdict(list)
                        
                        for p in state:
                            d = p['day']
                            if 'start_min' not in p:
                                p['start_min'] = time_to_min(p['start'])
                            if 'end_min' not in p:
                                p['end_min'] = time_to_min(p['end'])
                            s_val = p['start_min']
                            e_val = p['end_min']
                            t_id = p['teacher_id']
                            sec_id = p.get('section_id')
                            r_id = p['room_id']
                            
                            if sec_id:
                                sec_obj_t = sections_by_id.get(sec_id)
                                if not sec_obj_t: return False
                                cfg = get_section_day_config(sec_obj_t, d)
                                if s_val < (time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']) or \
                                   e_val > (time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']):
                                    return False
                                for b in cfg['breaks']:
                                    b_s = time_to_min(b[0]) if isinstance(b[0], str) else b[0]
                                    b_e = time_to_min(b[1]) if isinstance(b[1], str) else b[1]
                                    if not (e_val <= b_s or s_val >= b_e):
                                        return False
                                for prev in section_slots[sec_id]:
                                    if prev['day'] == d and not (e_val <= prev['start'] or s_val >= prev['end']):
                                        return False
                                section_slots[sec_id].append({'day': d, 'start': s_val, 'end': e_val})
                            
                            for prev in teacher_slots[t_id]:
                                if prev['day'] == d and not (e_val <= prev['start'] or s_val >= prev['end']):
                                    return False
                            teacher_slots[t_id].append({'day': d, 'start': s_val, 'end': e_val})
                            
                            for prev in room_slots[r_id]:
                                if prev['day'] == d and not (e_val <= prev['start'] or s_val >= prev['end']):
                                    return False
                            room_slots[r_id].append({'day': d, 'start': s_val, 'end': e_val})
                            
                        for t_id, slots in teacher_slots.items():
                            t_obj = teachers_by_id.get(t_id)
                            if not t_obj: return False
                            day_durations = collections.defaultdict(int)
                            day_slots = collections.defaultdict(list)
                            for sl in slots:
                                day_durations[sl['day']] += (sl['end'] - sl['start'])
                                day_slots[sl['day']].append(sl)
                                
                            daily_limit = t_obj.max_hours_per_day if (t_obj.max_hours_per_day and t_obj.max_hours_per_day > 0) else 360
                            for day, mins in day_durations.items():
                                if mins > daily_limit:
                                    return False
                            for day, sls in day_slots.items():
                                if sls:
                                    f_s = min(s['start'] for s in sls)
                                    l_e = max(s['end'] for s in sls)
                                    if (l_e - f_s) > t_obj.stay_window_hours:
                                        return False

                        sec_day_subs = collections.defaultdict(set)
                        for p in state:
                            if not p.get('section_id'): continue
                            d = p['day']
                            sec_id = p['section_id']
                            sub_id = p['subject_id']
                            sub_obj = subjects_by_id.get(sub_id)
                            if not sub_obj: return False
                            if not sub_obj.is_tle_specialization and sub_obj.name != 'Homeroom':
                                if sub_id in sec_day_subs[(sec_id, d)]:
                                    return False
                                sec_day_subs[(sec_id, d)].add(sub_id)
                        return True

                    nodes_explored_diag = 0
                    max_depth_reached_diag = 0
                    
                    def repair_deficit_recursive_diag(state, depth, rem_count):
                        nonlocal nodes_explored_diag, max_depth_reached_diag
                        nodes_explored_diag += 1
                        if depth > max_depth_reached_diag: max_depth_reached_diag = depth
                        
                        if rem_count == 0:
                            if validate_diag_state(state):
                                return state
                            return None
                        if depth > 3:
                            return None
                            
                        for t in _elig:
                            if t is None: continue
                            for d in days:
                                for s_time in get_section_slot_starts(_sec, d):
                                    r_id = _sub.lab_room_id if (_sub.requires_lab and _sub.lab_room_id) else rooms_by_sec.get(_sec.id, _sec.room_id)
                                    new_p = {
                                        'section_id': _sec.id,
                                        'subject_id': _sub.id,
                                        'subject_name': _sub.name,
                                        'teacher_id': t.id,
                                        'room_id': r_id,
                                        'day': d,
                                        'start': min_to_time(s_time),
                                        'end': min_to_time(s_time + 60),
                                        'is_soft_break_override': False,
                                        'is_pinned': False
                                    }
                                    
                                    conflict_p = None
                                    for p in state:
                                        if p.get('section_id') == _sec.id and p['day'] == d:
                                            p_start = p.get('start_min', time_to_min(p['start']))
                                            if p_start == s_time:
                                                conflict_p = p
                                                break
                                                
                                    if conflict_p:
                                        state_copy = [p for p in state if p != conflict_p]
                                        state_copy.append(new_p)
                                        
                                        c_sec_id = conflict_p['section_id']
                                        c_sub_id = conflict_p['subject_id']
                                        c_t_id = conflict_p['teacher_id']
                                        conflict_p_sub = subjects_by_id[c_sub_id]
                                        conflict_p_sec = next(s for s in target_sections if s.id == c_sec_id)
                                        
                                        for d_alt in days:
                                            for s_alt in get_section_slot_starts(conflict_p_sec, d_alt):
                                                r_alt_id = conflict_p_sub.lab_room_id if (conflict_p_sub.requires_lab and conflict_p_sub.lab_room_id) else rooms_by_sec.get(c_sec_id, conflict_p_sec.room_id)
                                                displaced_new_p = {
                                                    'section_id': c_sec_id,
                                                    'subject_id': c_sub_id,
                                                    'subject_name': conflict_p['subject_name'],
                                                    'teacher_id': c_t_id,
                                                    'room_id': r_alt_id,
                                                    'day': d_alt,
                                                    'start': min_to_time(s_alt),
                                                    'end': min_to_time(s_alt + 60),
                                                    'is_soft_break_override': False,
                                                    'is_pinned': False
                                                }
                                                
                                                sub_conflict = None
                                                for p in state_copy:
                                                    if p.get('section_id') == c_sec_id and p['day'] == d_alt:
                                                        p_start = p.get('start_min', time_to_min(p['start']))
                                                        if p_start == s_alt:
                                                            sub_conflict = p
                                                            break
                                                            
                                                if not sub_conflict:
                                                    state_copy_2 = list(state_copy) + [displaced_new_p]
                                                    if validate_diag_state(state_copy_2):
                                                        res = repair_deficit_recursive_diag(state_copy_2, depth + 1, rem_count - 1)
                                                        if res: return res
                                    else:
                                        state_copy = list(state) + [new_p]
                                        if validate_diag_state(state_copy):
                                            res = repair_deficit_recursive_diag(state_copy, depth + 1, rem_count - 1)
                                            if res: return res
                        return None
                        
                    repaired_result = repair_deficit_recursive_diag(copy.deepcopy(best_solution), 1, _still_missing)
                    dur_diag = (time.perf_counter() - t_diag_start) * 1000
                    
                    if repaired_result:
                        _reason_code_out = 'REPAIRABLE_BY_LOCAL_RELOCATION'
                        _reason_str = f"REPAIRABLE_BY_LOCAL_RELOCATION. Bounded relocation chain exists (depth<=3, runtime {dur_diag:.1f}ms, states {nodes_explored_diag})."
                        _suggestions.append(f"REPAIRABLE_BY_LOCAL_RELOCATION: Resolve via local relocation chain in {dur_diag:.1f}ms (states: {nodes_explored_diag}).")
                    else:
                        _reason_code_out = 'NOT_REPAIRED_WITHIN_SEARCH_BOUND'
                        _reason_str = f"NOT_REPAIRED_WITHIN_SEARCH_BOUND. Relocation search failed in {dur_diag:.1f}ms exploring {nodes_explored_diag} states."
                        
                        sorted_failures = sorted([(k, v) for k, v in _fail_counts.items() if v > 0], key=lambda x: x[1], reverse=True)
                        if not sorted_failures:
                            _suggestions.append("No qualification capacity found; no eligible teachers exist.")
                        else:
                            dom = sorted_failures[0][0]
                            if dom == 'no_eligible_teacher':
                                _reason_code_out = 'NO_ELIGIBLE_TEACHER'
                            elif dom in ['t_busy', 't_max_hrs', 't_stay_win']:
                                _reason_code_out = 'INSUFFICIENT_TEACHER_CAPACITY'
                            elif dom == 'sec_busy':
                                _reason_code_out = 'CURRICULUM_CONFIGURATION_ISSUE'
                            elif dom == 'r_busy':
                                _reason_code_out = 'NO_AVAILABLE_ROOM'
                            elif dom == 'shift_overlap':
                                _reason_code_out = 'NO_VALID_TIMESLOT'
                        
                        # Prioritize recommendations based on all constraints hit
                        for fail_type, count in sorted_failures:
                            if fail_type == 'no_eligible_teacher':
                                _suggestions.append(f"No qualified teacher may be available for the remaining required meetings. Verify teacher-subject assignments. ({count} rejections)")
                            elif fail_type == 't_busy':
                                _suggestions.append(f"Teacher availability or preferred working days may be preventing placement. Review the teacher's availability settings. ({count} rejections)")
                            elif fail_type == 't_max_hrs':
                                _suggestions.append(f"The assigned teacher may have reached the maximum weekly teaching load. Consider increasing the load limit or assigning another qualified teacher. ({count} rejections)")
                            elif fail_type == 't_stay_win':
                                _suggestions.append(f"The assigned teacher's stay window restriction is preventing placement. Check teacher settings. ({count} rejections)")
                            elif fail_type == 'sec_busy':
                                _suggestions.append(f"The section is busy with another subject during all available valid slots. Review section constraints and durations. ({count} rejections)")
                            elif fail_type == 'r_busy':
                                _suggestions.append(f"Classroom or laboratory availability may be causing conflicts. Check room assignments or add another eligible room if necessary. ({count} rejections)")
                            elif fail_type == 'shift_overlap':
                                _suggestions.append(f"The section or teacher may have no overlapping valid timeslots due to shift/break restrictions. Verify shift configurations. ({count} rejections)")

                _unresolvable.append({
                    'section': _sec.name, 'dept': _sec.department,
                    'grade': str(_sec.grade_level), 'subject': _sub.name,
                    'required': _sub.meetings_per_week,
                    'actual': _total_placed_final,
                    'deficit': _still_missing,
                    'reason_code': _reason_code_out,
                    'reason': _reason_str,
                    'reason_raw': _reason_str,
                    'suggestions': _suggestions,
                    'status': 'UNDER_DELIVERED',
                    'day': 'Week', 'soft_attempted': True,
                    'subject_id': _sub.id, 'subject_name': _sub.name,
                    'section_id': _sec.id,
                    'teacher_id': None, 'room_id': None, 'is_pinned': False
                })

        if fifth_pass_placements:
            best_solution = best_solution + fifth_pass_placements
            print(
                f"DEBUG: Fifth pass recovered {_fifth_pass_recovered} sessions. "
                f"best_solution len = {len(best_solution)}"
            )

        if _unresolvable:
            best_details = best_details + _unresolvable
            best_failed_count = len(best_details)
            print(
                f"DEBUG: {len(_unresolvable)} sessions remain unresolvable "
                f"after fifth pass."
            )

    # === INTEGRATE BOUNDED LOCAL REPAIR PHASE ===
    # Initialize repair metrics in repair_metrics dict
    repair_metrics = {
        'local_repair_enabled': ENABLE_LOCAL_REPAIR,
        'initial_scheduled_sessions': len(best_solution) if best_solution else 0,
        'final_scheduled_sessions': len(best_solution) if best_solution else 0,
        'sessions_repaired': 0,
        'deficits_before': 0,
        'deficits_after': 0,
        'repair_states_explored': 0,
        'repair_max_depth': 0,
        'repair_runtime_ms': 0.0,
        'repair_status': 'SKIPPED',
        'repair_error': None
    }

    if ENABLE_LOCAL_REPAIR and best_solution:
        t_repair_start = time.perf_counter()
        repair_metrics['repair_status'] = 'RUNNING'
        try:
            # 1. Identify all current deficits in best_solution
            placed_counts_init = {}
            for placement in best_solution:
                sec_id = placement['section_id']
                sub_id = placement['subject_id']
                placed_counts_init.setdefault(sec_id, {})
                placed_counts_init[sec_id][sub_id] = placed_counts_init[sec_id].get(sub_id, 0) + 1
            
            missing_items_repair = []
            deficits_before_count = 0
            for sec in target_sections:
                if sec is None: continue
                sec_reqs = sections_requirements.get(sec.id, [])
                checked_subs = set()
                for sub in sec_reqs:
                    if sub.id in checked_subs: continue
                    checked_subs.add(sub.id)
                    orig_sub = next((s for s in subjects if s.id == sub.id), sub)
                    required = getattr(orig_sub, 'meetings_per_week', getattr(sub, 'meetings_per_week', 0))
                    actual = placed_counts_init.get(sec.id, {}).get(sub.id, 0)
                    if actual < required:
                        missing_items_repair.append((sec, sub, required - actual))
                        deficits_before_count += (required - actual)
            
            repair_metrics['deficits_before'] = deficits_before_count
            
            if deficits_before_count > 0:
                # 2. Local repair DFS search (depth 3)
                current_state_repair = copy.deepcopy(best_solution)
                nodes_explored_repair = 0
                max_depth_reached_repair = 0
                
                # Dynamic Room caching
                rooms_by_sec = {s.id: s.room_id for s in target_sections if s}
                subjects_by_id = {sub.id: sub for sub in subjects}
                teachers_by_id = {t.id: t for t in teachers if t}
                sections_by_id = {s.id: s for s in target_sections if s}
                
                def validate_candidate_state_repair(state):
                    teacher_slots = collections.defaultdict(list)
                    section_slots = collections.defaultdict(list)
                    room_slots = collections.defaultdict(list)
                    
                    for p in state:
                        d = p['day']
                        if 'start_min' not in p:
                            p['start_min'] = time_to_min(p['start'])
                        if 'end_min' not in p:
                            p['end_min'] = time_to_min(p['end'])
                        s_val = p['start_min']
                        e_val = p['end_min']
                        t_id = p['teacher_id']
                        sec_id = p.get('section_id')
                        r_id = p['room_id']
                        
                        if sec_id:
                            cfg = get_section_day_config(sections_by_id.get(sec_id), d)
                            if s_val < (time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']) or \
                               e_val > (time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']):
                                return False
                            for b in cfg['breaks']:
                                b_s = time_to_min(b[0]) if isinstance(b[0], str) else b[0]
                                b_e = time_to_min(b[1]) if isinstance(b[1], str) else b[1]
                                if not (e_val <= b_s or s_val >= b_e):
                                    return False
                            for prev in section_slots[sec_id]:
                                if prev['day'] == d and not (e_val <= prev['start'] or s_val >= prev['end']):
                                    return False
                            section_slots[sec_id].append({'day': d, 'start': s_val, 'end': e_val})
                        
                        for prev in teacher_slots[t_id]:
                            if prev['day'] == d and not (e_val <= prev['start'] or s_val >= prev['end']):
                                return False
                        teacher_slots[t_id].append({'day': d, 'start': s_val, 'end': e_val})
                        
                        for prev in room_slots[r_id]:
                            if prev['day'] == d and not (e_val <= prev['start'] or s_val >= prev['end']):
                                return False
                        room_slots[r_id].append({'day': d, 'start': s_val, 'end': e_val})
                        
                    for t_id, slots in teacher_slots.items():
                        t_obj = teachers_by_id.get(t_id)
                        if not t_obj: return False
                        day_durations = collections.defaultdict(int)
                        day_slots = collections.defaultdict(list)
                        for sl in slots:
                            day_durations[sl['day']] += (sl['end'] - sl['start'])
                            day_slots[sl['day']].append(sl)
                            
                        daily_limit = t_obj.max_hours_per_day if (t_obj.max_hours_per_day and t_obj.max_hours_per_day > 0) else 360
                        for day, mins in day_durations.items():
                            if mins > daily_limit:
                                return False
                        for day, sls in day_slots.items():
                            if sls:
                                f_s = min(s['start'] for s in sls)
                                l_e = max(s['end'] for s in sls)
                                if (l_e - f_s) > t_obj.stay_window_hours:
                                    return False

                    sec_day_subs = collections.defaultdict(set)
                    for p in state:
                        if not p.get('section_id'): continue
                        d = p['day']
                        sec_id = p['section_id']
                        sub_id = p['subject_id']
                        sub_obj = subjects_by_id.get(sub_id)
                        if not sub_obj: return False
                        if not sub_obj.is_tle_specialization and sub_obj.name != 'Homeroom':
                            if sub_id in sec_day_subs[(sec_id, d)]:
                                return False
                            sec_day_subs[(sec_id, d)].add(sub_id)
                    return True

                # Preflight check on initial state
                if validate_candidate_state_repair(best_solution):
                    def repair_deficit_recursive(state, depth, rem_count):
                        nonlocal nodes_explored_repair, max_depth_reached_repair
                        nodes_explored_repair += 1
                        if depth > max_depth_reached_repair: max_depth_reached_repair = depth
                        
                        if rem_count == 0:
                            if validate_candidate_state_repair(state):
                                return state
                            return None
                        if depth > 3:
                            return None
                            
                        # Try to place
                        for sec_obj, sub_obj, deficit in missing_items_repair:
                            elig_teachers = []
                            for t in teachers:
                                if t is None: continue
                                t_subs = [s.strip() for s in (t.subjects or '').split(',') if s.strip()]
                                if sub_obj.name in t_subs or sub_obj.name.replace(' ', '') in [s.replace(' ', '') for s in t_subs]:
                                    elig_teachers.append(t)
                                    
                            for t in elig_teachers:
                                for d in days:
                                    for s_time in get_section_slot_starts(sec_obj, d):
                                        r_id = sub_obj.lab_room_id if (sub_obj.requires_lab and sub_obj.lab_room_id) else rooms_by_sec.get(sec_obj.id, sec_obj.room_id)
                                        new_p = {
                                            'section_id': sec_obj.id,
                                            'subject_id': sub_obj.id,
                                            'subject_name': sub_obj.name,
                                            'teacher_id': t.id,
                                            'room_id': r_id,
                                            'day': d,
                                            'start': min_to_time(s_time),
                                            'end': min_to_time(s_time + 60),
                                            'is_soft_break_override': False,
                                            'is_pinned': False
                                        }
                                        
                                        conflict_p = None
                                        for p in state:
                                            if p.get('section_id') == sec_obj.id and p['day'] == d:
                                                p_start = p.get('start_min', time_to_min(p['start']))
                                                if p_start == s_time:
                                                    conflict_p = p
                                                    break
                                                    
                                        if conflict_p:
                                            state_copy = [p for p in state if p != conflict_p]
                                            state_copy.append(new_p)
                                            
                                            c_sec_id = conflict_p['section_id']
                                            c_sub_id = conflict_p['subject_id']
                                            c_t_id = conflict_p['teacher_id']
                                            conflict_p_sub = subjects_by_id[c_sub_id]
                                            conflict_p_sec = next(s for s in target_sections if s.id == c_sec_id)
                                            
                                            for d_alt in days:
                                                for s_alt in get_section_slot_starts(conflict_p_sec, d_alt):
                                                    r_alt_id = conflict_p_sub.lab_room_id if (conflict_p_sub.requires_lab and conflict_p_sub.lab_room_id) else rooms_by_sec.get(c_sec_id, conflict_p_sec.room_id)
                                                    displaced_new_p = {
                                                        'section_id': c_sec_id,
                                                        'subject_id': c_sub_id,
                                                        'subject_name': conflict_p['subject_name'],
                                                        'teacher_id': c_t_id,
                                                        'room_id': r_alt_id,
                                                        'day': d_alt,
                                                        'start': min_to_time(s_alt),
                                                        'end': min_to_time(s_alt + 60),
                                                        'is_soft_break_override': False,
                                                        'is_pinned': False
                                                    }
                                                    
                                                    sub_conflict = None
                                                    for p in state_copy:
                                                        if p.get('section_id') == c_sec_id and p['day'] == d_alt:
                                                            p_start = p.get('start_min', time_to_min(p['start']))
                                                            if p_start == s_alt:
                                                                sub_conflict = p
                                                                break
                                                                
                                                    if not sub_conflict:
                                                        state_copy_2 = list(state_copy) + [displaced_new_p]
                                                        if validate_candidate_state_repair(state_copy_2):
                                                            res = repair_deficit_recursive(state_copy_2, depth + 1, rem_count - 1)
                                                            if res: return res
                                        else:
                                            state_copy = list(state) + [new_p]
                                            if validate_candidate_state_repair(state_copy):
                                                res = repair_deficit_recursive(state_copy, depth + 1, rem_count - 1)
                                                if res: return res
                        return None
                        
                    repaired_result = repair_deficit_recursive(current_state_repair, 1, deficits_before_count)
                    if repaired_result and len(repaired_result) > len(best_solution) and validate_candidate_state_repair(repaired_result):
                        repair_metrics['sessions_repaired'] = len(repaired_result) - len(best_solution)
                        best_solution = repaired_result
                        repair_metrics['repair_status'] = 'SUCCESS'
                        
                        _unresolvable.clear()
                        best_details.clear()
                        best_failed_count = 0
                    else:
                        repair_metrics['repair_status'] = 'FAILED'
                else:
                    repair_metrics['repair_status'] = 'INITIAL_STATE_INVALID'
                
                repair_metrics['repair_states_explored'] = nodes_explored_repair
                repair_metrics['repair_max_depth'] = max_depth_reached_repair
                
        except Exception as ex_repair:
            repair_metrics['repair_status'] = 'ERROR'
            repair_metrics['repair_error'] = str(ex_repair)
            import traceback
            traceback.print_exc()
            
        dur_repair = (time.perf_counter() - t_repair_start) * 1000
        repair_metrics['repair_runtime_ms'] = dur_repair
        repair_metrics['final_scheduled_sessions'] = len(best_solution) if best_solution else 0
        repair_metrics['deficits_after'] = max(0, repair_metrics['deficits_before'] - repair_metrics['sessions_repaired'])

    # TARGET-AWARE TEACHER REALLOCATION REPAIR PASS (Post-Processing)
    if phase == 'jhs' and best_solution:
        print("DEBUG: Starting Target-Aware Teacher Reallocation Repair Pass...")
        reallocation_pairs = [
            {'subject_name': 'English 10', 'grade': '10', 'over_name': 'JEDuya', 'under_name': 'CLDeJesus'},
            {'subject_name': 'Math 8', 'grade': '8', 'over_name': 'JLCochon', 'under_name': 'PNParajas'},
            {'subject_name': 'AP 9', 'grade': '9', 'over_name': 'IMNerona', 'under_name': 'CPMarcelo'}
        ]
        t_by_name = {t.name: t for t in teachers}
        sub_by_name_dept = {(s.name.strip(), s.department): s for s in subjects}
        sec_by_id = {sec.id: sec for sec in target_sections}
        
        def local_check_overlap(s1, e1, s2, e2):
            return not (e1 <= s2 or s1 >= e2)

        reallocation_logs = []
        teacher_busy = collections.defaultdict(lambda: collections.defaultdict(list))
        for p in best_solution:
            tid = p.get('teacher_id')
            if tid:
                day = p['day']
                s_min = time_to_min(p['start'])
                e_min = time_to_min(p['end'])
                teacher_busy[tid][day].append((s_min, e_min))

        for pair in reallocation_pairs:
            sub_name = pair['subject_name']
            grade = pair['grade']
            over_name = pair['over_name']
            under_name = pair['under_name']
            
            over_t = t_by_name.get(over_name)
            under_t = t_by_name.get(under_name)
            sub_obj = sub_by_name_dept.get((sub_name, 'JHS'))
            
            if not over_t or not under_t or not sub_obj:
                msg = f"Reallocation pair {sub_name} skipped: Missing models in JHS context."
                reallocation_logs.append(msg)
                continue
                
            over_sections = set()
            for p in best_solution:
                if p.get('teacher_id') == over_t.id and p.get('subject_id') == sub_obj.id:
                    sec_id = p.get('section_id')
                    if sec_id:
                        over_sections.add(sec_id)
            
            # Skip if already at or below target
            over_target = teacher_target_limits.get((over_t.id, sub_obj.id), 0)
            if len(over_sections) <= over_target:
                continue
                        
            success = False
            for sec_id in sorted(list(over_sections)):
                sec_obj = sec_by_id.get(sec_id)
                if not sec_obj: continue
                sec_name = sec_obj.name
                sec_placements = [p for p in best_solution if p.get('section_id') == sec_id and p.get('subject_id') == sub_obj.id]
                
                has_overlap = False
                for p in sec_placements:
                    day = p['day']
                    s_min = time_to_min(p['start'])
                    e_min = time_to_min(p['end'])
                    
                    for u_start, u_end in teacher_busy[under_t.id][day]:
                        if local_check_overlap(s_min, e_min, u_start, u_end):
                            has_overlap = True
                            break
                    if has_overlap:
                        break
                        
                if has_overlap:
                    continue
                    
                max_daily_mins = under_t.max_hours_per_day if (under_t.max_hours_per_day and under_t.max_hours_per_day > 0) else 360
                load_ok = True
                for p in sec_placements:
                    day = p['day']
                    s_min = time_to_min(p['start'])
                    e_min = time_to_min(p['end'])
                    dur = e_min - s_min
                    curr_load = sum(ue - us for us, ue in teacher_busy[under_t.id][day])
                    if curr_load + dur > max_daily_mins:
                        load_ok = False
                        break
                        
                if not load_ok:
                    continue
                    
                for p in best_solution:
                    if p.get('section_id') == sec_id and p.get('subject_id') == sub_obj.id:
                        p['teacher_id'] = under_t.id
                        
                for p in sec_placements:
                    day = p['day']
                    s_min = time_to_min(p['start'])
                    e_min = time_to_min(p['end'])
                    if (s_min, e_min) in teacher_busy[over_t.id][day]:
                        teacher_busy[over_t.id][day].remove((s_min, e_min))
                    teacher_busy[under_t.id][day].append((s_min, e_min))
                    
                success = True
                msg = f"SUCCESS: Reassigned section {sec_name} of {sub_name} from {over_name} to {under_name}."
                reallocation_logs.append(msg)
                break
                
            if not success:
                msg = f"FAILED: Could not safely reassign any section of {sub_name} from {over_name} to {under_name} due to schedule overlaps or daily load constraints."
                reallocation_logs.append(msg)
                
        repair_metrics['reallocation_repair_logs'] = reallocation_logs

    # Audits the final best_solution to ensure all sections meet their required weekly frequencies
    audit_records = []
    print(f"DEBUG FINAL LEN: {len(best_solution) if best_solution else 0}")
    if best_solution:
        # Group placements by section_id -> subject_id -> count
        placed_counts = {}
        for placement in best_solution:
            sec_id = placement['section_id']
            sub_id = placement['subject_id']
            if sec_id not in placed_counts:
                placed_counts[sec_id] = {}
            placed_counts[sec_id][sub_id] = placed_counts[sec_id].get(sub_id, 0) + 1
            
        for sec in target_sections:
            if sec is None: continue
            sec_reqs = sections_requirements.get(sec.id, [])
            checked_subs = set()
            for sub in sec_reqs:
                if sub.id in checked_subs: continue
                checked_subs.add(sub.id)
                
                orig_sub = next((s for s in subjects if s.id == sub.id), sub)
                required = getattr(orig_sub, 'meetings_per_week', getattr(sub, 'meetings_per_week', 0))
                actual = placed_counts.get(sec.id, {}).get(sub.id, 0)
                if actual < required:
                    
                    # Try to find corresponding unresolvable reason from the 5th pass
                    reason_raw = "N/A"
                    reason_code = "UNKNOWN"
                    suggestions_out = []
                    for unres in _unresolvable:
                        if unres.get('section_id') == sec.id and unres.get('subject_id') == sub.id:
                            reason_raw = unres.get('reason_raw', 'N/A')
                            reason_code = unres.get('reason_code', 'UNKNOWN')
                            suggestions_out = unres.get('suggestions', [])
                            break

                    audit_records.append({
                        'section': sec.name,
                        'dept': sec.department,
                        'grade': str(sec.grade_level),
                        'subject': sub.name,
                        'required': required,
                        'actual': actual,
                        'deficit': required - actual,
                        'status': 'UNDER_DELIVERED',
                        'reason_raw': reason_raw,
                        'reason_code': reason_code,
                        'suggestions': suggestions_out
                    })
                    audit_records.append({
                        'section': sec.name,
                        'dept': sec.department,
                        'grade': str(sec.grade_level),
                        'subject': sub.name,
                        'required': required,
                        'actual': actual,
                        'deficit': required - actual,
                        'status': 'OVER_DELIVERED',
                        'reason_raw': 'Exceeded meetings_per_week'
                    })

    # --- FINAL SCHEDULE AUDIT (Phase 2 Output) ---
    final_audit = []
    if best_solution:
        for sec in target_sections:
            if sec is None: continue
            for sub in sections_requirements.get(sec.id, []):
                # Target
                p1_t_id = phase1_allocation.get((sec.id, sub.id))
                p1_t = next((t for t in teachers if t.id == p1_t_id), None) if p1_t_id else None
                
                # Final
                final_t_id = next((p.get('teacher_id') for p in best_solution if p.get('section_id') == sec.id and p.get('subject_id') == sub.id), None)
                final_t = next((t for t in teachers if t.id == final_t_id), None) if final_t_id else None
                
                if p1_t and final_t:
                    status = 'COMPLETE' if p1_t_id == final_t_id else 'DEVIATED (REASSIGNMENT)'
                    target = teacher_target_limits.get((final_t_id, sub.id), 0)
                    
                    final_audit.append({
                        'Section': sec.name,
                        'Subject': sub.name,
                        'Grade': str(sec.grade_level),
                        'Allocated_Teacher': p1_t.name,
                        'Final_Teacher': final_t.name,
                        'Target': target,
                        'Status': status
                    })
                    
    # === START COMPLETENESS ENFORCEMENT LAYER ===
    if audit_records and any(r.get('status') == 'UNDER_DELIVERED' for r in audit_records):
        # 1. EARLY FEASIBILITY CHECK
        total_req_mins = sum(getattr(s, 'duration_mins', 45) * getattr(s, 'meetings_per_week', 0) for sec in target_sections for s in sections_requirements.get(sec.id, []))
        total_avail_mins = 0
        for sec in target_sections:
            for day in days:
                cfg = get_section_day_config(sec, day)
                s_min = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
                e_min = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
                day_mins = e_min - s_min
                for b in cfg['breaks']:
                    day_mins -= (time_to_min(b[1]) if isinstance(b[1], str) else b[1]) - (time_to_min(b[0]) if isinstance(b[0], str) else b[0])
                total_avail_mins += day_mins
        
        if total_avail_mins < total_req_mins:
            import json as _json
            
            trace_rec = {
                'section': 'N/A', 'dept': 'N/A', 'grade': 'N/A', 'subject': 'N/A',
                'reason_code': 'EARLY_FEASIBILITY_FAILED', 'reason_raw': 'Total required minutes exceed total available minutes.', 'day': 'N/A'
            }
            
            diag = {
                "status": "FAILED - MISSING REQUIRED SUBJECTS", 
                "failed_completeness": [], 
                "trace": excluded_trace + [trace_rec],
                "phase": phase,
                "departments": ['JHS'] if phase == 'jhs' else (['SHS'] if phase == 'shs' else ['JHS', 'SHS']),
                "total_failures": 1,
                "breakdown": {"EARLY_FEASIBILITY_FAILED": 1}
            }
            
            duration = round(time.time() - start_time_proc, 4)
            if commit:
                conflict_log_json = _json.dumps(diag)
                school_year = settings.get('school_year', 'S.Y. 2024-2025')
                
                if phase.upper() not in ['JHS', 'SHS']:
                    raise ValueError(f"Architectural Rule Violation: ScheduleRun can only be committed with a specific department (JHS or SHS). Received phase: '{phase}'")
                
                ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).update({'is_active': False})
                target_run = ScheduleRun(
                    duration=duration, conflicts=1, 
                    conflict_log=conflict_log_json, is_active=True, school_year=school_year,
                    department=phase.upper()
                )
                db.session.add(target_run)
                try:
                    db.session.commit()
                except Exception as e:
                    db.session.rollback()

            diag['final_allocation_audit'] = final_audit
            diag['target_allocation_audit'] = phase1_audit_log
            return False, duration, 1, "EARLY_FEASIBILITY_FAILED", diag

        # 2. ITERATIVE COMPLETION LOOP
        max_iterations = kwargs.get('completeness_iterations', 5)
        
        for iteration in range(max_iterations):
            missing_items = [r for r in audit_records if r.get('status') == 'UNDER_DELIVERED']
            if not missing_items:
                break
                
            placements_made = 0
            
            # Reconstruct global busy state from best_solution
            rec_t_busy = {t.id: {d: set() for d in days} for t in teachers}
            rec_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
            for placement in best_solution:
                s_m = time_to_min(placement.get('start', '00:00'))
                e_m = time_to_min(placement.get('end', '00:00'))
                slots = set(range(s_m, e_m, 5))
                t_id = placement.get('teacher_id')
                r_id = placement.get('room_id')
                day = placement.get('day')
                if t_id is not None and t_id in rec_t_busy: rec_t_busy[t_id][day].update(slots)
                if r_id is not None and r_id in rec_r_busy: rec_r_busy[r_id][day].update(slots)
                
            for m in missing_items:
                sec_obj = next((s for s in target_sections if s.name == m['section']), None)
                if not sec_obj: continue
                sub_obj = next((s for s in subjects if s.name == m['subject'] and s.id in [x.id for x in sections_requirements.get(sec_obj.id, [])]), None)
                if not sub_obj: continue
                
                deficit = m['deficit']
                if deficit <= 0: continue
                
                # Inline gap finder
                def _find_gap(day, duration, t_list, r_list):
                    cfg = get_section_day_config(sec_obj, day)
                    day_placements = sorted([p for p in best_solution if p.get('day') == day and p.get('section_id') == sec_obj.id], key=lambda x: time_to_min(x.get('start', '00:00')))
                    blocked = []
                    for b in cfg['breaks']:
                        blocked.append((time_to_min(b[0]) if isinstance(b[0], str) else b[0], time_to_min(b[1]) if isinstance(b[1], str) else b[1]))
                    if 'blocked_slots' in cfg: blocked.extend(cfg['blocked_slots'])
                    for p in day_placements: blocked.append((time_to_min(p.get('start', '00:00')), time_to_min(p.get('end', '00:00'))))
                    blocked.sort()
                    merged = []
                    for b in blocked:
                        if not merged: merged.append(list(b))
                        else:
                            if b[0] <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b[1])
                            else: merged.append(list(b))
                    d_start = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
                    d_end = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
                    curr_time = d_start
                    gaps = []
                    for b in merged:
                        if b[0] - curr_time >= duration: gaps.append((curr_time, b[0]))
                        curr_time = max(curr_time, b[1])
                    if d_end - curr_time >= duration: gaps.append((curr_time, d_end))
                    
                    for g_start, g_end in gaps:
                        for s_time in range(g_start, g_end - duration + 1, 5):
                            e_time = s_time + duration
                            slots = set(range(s_time, e_time, 5))
                            for t in t_list:
                                if slots.isdisjoint(rec_t_busy.get(t.id, {}).get(day, set())):
                                    is_valid, _ = validate_teacher_placement(
                                        t, day, s_time, duration, rec_t_busy.get(t.id, {}).get(day, set()), 
                                        check_db=True, ignore_db_state=ignore_db_state, 
                                        soft_tolerances={'load_grace_mins': 40, 'stay_window_grace_mins': 30}
                                    )
                                    if not is_valid: continue
                                    for r in r_list:
                                        if slots.isdisjoint(rec_r_busy.get(r.id, {}).get(day, set())):
                                            return s_time, e_time, t.id, r.id
                    return None
                
                c_locked_t_id = next(
                    (
                        p.get('teacher_id')
                        for p in best_solution
                        if p.get('subject_id') == sub_obj.id
                        and p.get('section_id') == sec_obj.id
                        and p.get('teacher_id') is not None
                    ),
                    None
                )
                
                if c_locked_t_id:
                    c_teachers = [
                        t for t in sec_teachers_map.get(sub_obj.id, [])
                        if t.id == c_locked_t_id
                    ]
                else:
                    c_teachers = sec_teachers_map.get(sub_obj.id, [])
                c_rooms = classrooms
                if getattr(sub_obj, 'requires_lab', False) and getattr(sub_obj, 'lab_room_id', None):
                    c_rooms = [r for r in classrooms if r.id == sub_obj.lab_room_id]
                elif sec_obj.room_id:
                    c_rooms = [r for r in classrooms if r.id == sec_obj.room_id]
                    
                placed = False
                m_days = {p['day'] for p in best_solution if p['subject_id'] == sub_obj.id and p.get('section_id') == sec_obj.id}
                avail_days = [d for d in days if d not in m_days]
                for day in avail_days:
                    gap = _find_gap(day, sub_obj.duration_mins, c_teachers, c_rooms)
                    if gap:
                        s_m, e_m, t_m, r_m = gap
                        best_solution.append({
                            'section_id': sec_obj.id, 'subject_id': sub_obj.id, 'subject_name': sub_obj.name, 
                            'teacher_id': t_m, 'room_id': r_m, 'day': day, 
                            'start': min_to_time(s_m), 'end': min_to_time(e_m), 'is_pinned': False
                        })
                        m_slots = set(range(s_m, e_m, 5))
                        if t_m: rec_t_busy[t_m][day].update(m_slots)
                        if r_m: rec_r_busy[r_m][day].update(m_slots)
                        placements_made += 1
                        m['actual'] += 1
                        m['deficit'] -= 1
                        if m['deficit'] <= 0:
                            m['status'] = 'DELIVERED'
                        placed = True
                        break

            if placements_made == 0:
                break # No progress possible
                
        # Cross-Shift Stay Window Repair Heuristic
        if phase in ['jhs', 'all'] and best_solution:
            if progress_callback:
                progress_callback(88, "Repairing JHS cross-shift stay windows...")
            repair_cross_shift_stay_windows(best_solution, target_sections, teachers, classrooms, settings)
        
        # FINAL PRE-COMMIT VALIDATION (Invariant Enforcer)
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

        final_placed_counts = {}
        final_day_counts = {}
        for p in (best_solution or []):
            s_id = p.get('section_id')
            sub_id = p.get('subject_id')
            d = p.get('day')
            if s_id and sub_id:
                final_placed_counts.setdefault(s_id, {})
                final_placed_counts[s_id][sub_id] = final_placed_counts[s_id].get(sub_id, 0) + 1
                final_day_counts.setdefault(s_id, {})
                final_day_counts[s_id].setdefault(d, set())
                if sub_id in final_day_counts[s_id][d]:
                    raise Exception(f"INVARIANT VIOLATION: Same-day duplicate for subject_id {sub_id} on {d} in section {s_id}")
                final_day_counts[s_id][d].add(sub_id)

        for sec in target_sections:
            if sec is None: continue
            checked_final_subs = set()
            for sub in sections_requirements.get(sec.id, []):
                if sub.id in checked_final_subs: continue
                checked_final_subs.add(sub.id)
                orig_sub = next((s for s in subjects if s.id == sub.id), sub)
                req = getattr(orig_sub, 'meetings_per_week', getattr(sub, 'meetings_per_week', 0))
                act = final_placed_counts.get(sec.id, {}).get(sub.id, 0)
                if act > req:
                    raise Exception(f"INVARIANT VIOLATION: Over-delivered {sub.name} in section {sec.name}. Actual: {act}, Required: {req}")
        
        still_missing = [r for r in audit_records if r.get('status') == 'UNDER_DELIVERED']
        if still_missing:
            import json as _json
            
            duration = round(time.time() - start_time_proc, 4)
            
            # --- START: Teacher Recommendation Engine ---
            rec_t_busy = {t.id: {d: set() for d in days} for t in teachers}
            rec_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
            t_load_mins = {t.id: 0 for t in teachers}
            for placement in best_solution:
                s_m = time_to_min(placement.get('start', '00:00'))
                e_m = time_to_min(placement.get('end', '00:00'))
                slots = set(range(s_m, e_m, 5))
                t_id = placement.get('teacher_id')
                r_id = placement.get('room_id')
                day = placement.get('day')
                if t_id is not None and t_id in rec_t_busy and day in days: 
                    rec_t_busy[t_id][day].update(slots)
                    t_load_mins[t_id] += (e_m - s_m)
                if r_id is not None and r_id in rec_r_busy and day in days: 
                    rec_r_busy[r_id][day].update(slots)
            # --- END: Reconstruct Global State ---
            
            for r in still_missing:
                r['day'] = 'N/A'
                if not r.get('reason_code') or r['reason_code'] == 'UNKNOWN': 
                    r['reason_code'] = 'MISSING_REQUIRED_SUBJECT'
                if not r.get('reason_raw') or r['reason_raw'] == 'N/A': 
                    r['reason_raw'] = 'Required subject was not fully scheduled.'
                
                # --- Teacher Recommendation System ---
                r['recommended_teachers'] = []
                r['recommended_tiers'] = []
                sec_obj = next((s for s in target_sections if s.name == r.get('section')), None)
                sub_obj = next((s for s in subjects if s.name == r.get('subject') and (sec_obj and s.id in [x.id for x in sections_requirements.get(sec_obj.id, [])])), None)
                if sec_obj and sub_obj:
                    assigned_t_ids = {p['teacher_id'] for p in best_solution if p['subject_id'] == sub_obj.id and p.get('section_id') == sec_obj.id and p.get('teacher_id')}
                    c_rooms = classrooms
                    if getattr(sub_obj, 'requires_lab', False) and getattr(sub_obj, 'lab_room_id', None):
                        c_rooms = [rm for rm in classrooms if rm.id == sub_obj.lab_room_id]
                    elif sec_obj.room_id:
                        c_rooms = [rm for rm in classrooms if rm.id == sec_obj.room_id]
                        
                    raw_eligible = teachers_by_sub_gl.get(sub_obj.id, {}).get(str(sec_obj.grade_level), [])
                    raw_eligible_ids = {tx.id for tx in raw_eligible}
                    
                    # Bypass apply_adviser_rule to ensure all eligible active teachers are evaluated
                    eligible = [t for t in teachers if t.department in [phase.upper(), 'Both'] or getattr(t, 'is_hybrid', False)]
                    
                    tier1 = []
                    tier2 = []
                    tier3 = []
                    
                    for t in eligible:
                        if t.id in assigned_t_ids or not t.is_active: continue
                        
                        valid_timeslots = 0
                        duration_req = sub_obj.duration_mins
                        for day in days:
                            cfg = get_section_day_config(sec_obj, day)
                            day_placements = sorted([p for p in best_solution if p.get('day') == day and p.get('section_id') == sec_obj.id], key=lambda x: time_to_min(x.get('start', '00:00')))
                            blocked = []
                            for b in cfg['breaks']:
                                blocked.append((time_to_min(b[0]) if isinstance(b[0], str) else b[0], time_to_min(b[1]) if isinstance(b[1], str) else b[1]))
                            if 'blocked_slots' in cfg: blocked.extend(cfg['blocked_slots'])
                            for p in day_placements: blocked.append((time_to_min(p.get('start', '00:00')), time_to_min(p.get('end', '00:00'))))
                            blocked.sort()
                            merged = []
                            for b in blocked:
                                if not merged: merged.append(list(b))
                                else:
                                    if b[0] <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b[1])
                                    else: merged.append(list(b))
                            d_start = time_to_min(cfg['start']) if isinstance(cfg['start'], str) else cfg['start']
                            d_end = time_to_min(cfg['end']) if isinstance(cfg['end'], str) else cfg['end']
                            curr_time = d_start
                            gaps = []
                            for b in merged:
                                if b[0] - curr_time >= duration_req: gaps.append((curr_time, b[0]))
                                curr_time = max(curr_time, b[1])
                            if d_end - curr_time >= duration_req: gaps.append((curr_time, d_end))
                            
                            for g_start, g_end in gaps:
                                for s_time in range(g_start, g_end - duration_req + 1, 5):
                                    e_time = s_time + duration_req
                                    slots = set(range(s_time, e_time, 5))
                                    is_valid, _ = validate_teacher_placement(
                                        t, day, s_time, duration_req, rec_t_busy.get(t.id, {}).get(day, set()),
                                        check_db=False, ignore_db_state=True
                                    )
                                    if is_valid:
                                        room_ok = False
                                        for rm in c_rooms:
                                            if slots.isdisjoint(rec_r_busy.get(rm.id, {}).get(day, set())):
                                                room_ok = True
                                                break
                                        if room_ok:
                                            valid_timeslots += 1
                        
                        if valid_timeslots == 0:
                            continue  # Exclude candidates who cannot physically accommodate the section

                        daily_max_mins = t.max_hours_per_day if (t.max_hours_per_day and t.max_hours_per_day > 0) else 360
                        max_load_mins = daily_max_mins * 5
                        curr_load_mins = t_load_mins.get(t.id, 0)
                        rem_cap_mins = max_load_mins - curr_load_mins
                        
                        if rem_cap_mins <= 0:
                            continue # Exclude candidates who are overloaded

                        pref_days = (t.preferred_days or "Mon-Fri").lower()
                        cap_score = min(100, max(0, (rem_cap_mins / max_load_mins) * 100)) if max_load_mins > 0 else 0
                        slots_score = min(100, (valid_timeslots / 20) * 100)
                        day_match_score = 100 if "mon-fri" in pref_days else 50
                        shift_score = 100
                        total_score = round((slots_score * 0.60) + (cap_score * 0.20) + (day_match_score * 0.10) + (shift_score * 0.10))
                        
                        is_tier1 = t.id in raw_eligible_ids
                        is_same_grade = gl_match(str(sec_obj.grade_level), t.grade_levels)
                        is_tier2 = not is_tier1 and is_same_grade
                        is_tier3 = not is_tier1 and not is_tier2
                        
                        reasons = []
                        if is_tier1:
                            reasons.append("Same subject specialization")
                            reasons.append(f"Currently teaches Grade {sec_obj.grade_level}" if "," not in str(sec_obj.grade_level) else "Currently teaches same grade")
                            if valid_timeslots > 0: reasons.append("Has valid remaining timeslots")
                            if (rem_cap_mins / 60.0) > 10: reasons.append("Lower weekly load")
                        elif is_tier2:
                            reasons.append(f"Currently teaches Grade {sec_obj.grade_level}" if "," not in str(sec_obj.grade_level) else "Currently teaches same grade")
                            if valid_timeslots > 0: reasons.append("Has valid remaining timeslots")
                            if (rem_cap_mins / 60.0) > 10: reasons.append("Lower weekly load")
                            reasons.append("Subject reassignment may be required")
                        else:
                            reasons.append("Same department")
                            reasons.append("Available teaching capacity")
                            if valid_timeslots > 0: reasons.append("Valid remaining timeslots")
                            reasons.append("Administrative reassignment required")
                        
                        success = "HIGH" if total_score > 70 else "MEDIUM" if total_score > 40 else "LOW"
                        
                        teacher_data = {
                            'name': t.name,
                            'subjects': t.subjects or 'None',
                            'grade_levels': t.grade_levels or 'None',
                            'score': total_score,
                            'weekly_load': curr_load_mins,
                            'max_load': max_load_mins,
                            'remaining_capacity': rem_cap_mins,
                            'valid_timeslots': valid_timeslots,
                            'reasons': reasons,
                            'success': success
                        }
                        
                        if is_tier1:
                            tier1.append(teacher_data)
                        elif is_tier2:
                            tier2.append(teacher_data)
                        else:
                            tier3.append(teacher_data)
                        
                    tier1.sort(key=lambda x: x['score'], reverse=True)
                    tier2.sort(key=lambda x: x['score'], reverse=True)
                    tier3.sort(key=lambda x: x['score'], reverse=True)
                    
                    tiers = []
                    if tier1:
                        tiers.append({"tier_label": "Best Match", "teachers": tier1})
                    if tier2:
                        tiers.append({"tier_label": "Same Grade Candidates", "teachers": tier2})
                    if tier3:
                        tiers.append({"tier_label": "Same Department Candidates", "teachers": tier3})
                        
                    r['recommended_tiers'] = tiers
                    r['recommended_teachers'] = (tier1 + tier2 + tier3)[:3]
                # --- End Teacher Recommendation System ---
                
            diag = {
                "status": "FAILED - MISSING REQUIRED SUBJECTS", 
                "failed_completeness": still_missing,
                "phase": phase,
                "departments": ['JHS'] if phase == 'jhs' else (['SHS'] if phase == 'shs' else ['JHS', 'SHS']),
                "total_failures": len(still_missing),
                "breakdown": {"MISSING_REQUIRED_SUBJECT": len(still_missing)},
                "trace": excluded_trace + still_missing,
                "best_solution": best_solution
            }
            diag.update(repair_metrics)
            
            if commit:
                conflict_log_json = _json.dumps(diag)
                school_year = settings.get('school_year', 'S.Y. 2024-2025')
                
                if phase.upper() not in ['JHS', 'SHS']:
                    raise ValueError(f"Architectural Rule Violation: ScheduleRun can only be committed with a specific department (JHS or SHS). Received phase: '{phase}'")
                
                ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).update({'is_active': False})
                target_run = ScheduleRun(
                    duration=duration, conflicts=len(still_missing), 
                    conflict_log=conflict_log_json, is_active=True, school_year=school_year,
                    department=phase.upper()
                )
                db.session.add(target_run)
                try:
                    db.session.commit()
                except Exception as e:
                    print(f"Error saving failed run to DB: {e}")
                    db.session.rollback()
                    
            diag['final_allocation_audit'] = final_audit
            diag['target_allocation_audit'] = phase1_audit_log
            import json
            with open('debug_best_solution.json', 'w') as f:
                json.dump([p for p in best_solution] if best_solution else [], f, default=str)
            with open('debug_unresolvable.json', 'w') as f:
                json.dump(_unresolvable, f, default=str)
            return False, duration, len(still_missing), "Missing Required Subjects", diag
            
    # === END COMPLETENESS ENFORCEMENT LAYER ===

    # === START STATE RECONCILIATION LAYER ===
    final_violations_log = []
    transient_events_log = []
    
    # Pre-compute an audit map for fast lookup: (section, subject) -> status
    audit_map = {}
    for r in audit_records:
        audit_map[(r.get('section'), r.get('subject'))] = r.get('status')
        
    for rec in best_details:
        if not isinstance(rec, dict): continue
        sec_name = rec.get('section')
        sub_name = rec.get('subject')
        
        status = audit_map.get((sec_name, sub_name))
        
        if status == 'UNDER_DELIVERED':
            rec['lifecycle_state'] = 'ACTIVE'
            final_violations_log.append(rec)
        elif status in ('DELIVERED', 'OVER_DELIVERED'):
            rec['lifecycle_state'] = 'RESOLVED'
            transient_events_log.append(rec)
        else:
            rec['lifecycle_state'] = 'INVALIDATED'
            transient_events_log.append(rec)
            
    best_failed_count = len(final_violations_log)
    # === END STATE RECONCILIATION LAYER ===

    # Build structured diagnostic report from final_violations_log
    import json as _json
    breakdown = {}
    for rec in final_violations_log:
        code = rec.get('reason_code', 'UNRESOLVED_CONFLICT') if isinstance(rec, dict) else 'UNRESOLVED_CONFLICT'
        breakdown[code] = breakdown.get(code, 0) + 1
    
    duration = round(time.time() - start_time_proc, 4)
    first_pass_failures = best_failed_count + _retry_recovered + _third_pass_recovered
    retry_recovery_rate = round(
        ((_retry_recovered + _third_pass_recovered) / first_pass_failures * 100), 1
    ) if first_pass_failures > 0 else 100.0
    
    def compute_quality_score(solution, valid_days):
        if not solution: return 0.0
        
        # 1. Teacher Contiguity (45%)
        teacher_days = {}
        for p in solution:
            if not p.get('teacher_id'): continue
            k = (p['teacher_id'], p['day'])
            if k not in teacher_days:
                teacher_days[k] = {'mins': 0, 'slots': []}
            start_m = time_to_min(p['start'])
            end_m = time_to_min(p['end'])
            teacher_days[k]['mins'] += (end_m - start_m)
            teacher_days[k]['slots'].append((start_m, end_m))
            
        tc_score = 1.0
        if teacher_days:
            tc_ratios = []
            for k, data in teacher_days.items():
                min_start = min(s[0] for s in data['slots'])
                max_end = max(s[1] for s in data['slots'])
                span = max_end - min_start
                # Penalize large gaps, reward tightly packed schedules
                tc_ratios.append(data['mins'] / span if span > 0 else 1.0)
            tc_score = sum(tc_ratios) / len(tc_ratios)
            
        # 2. Day Balance (35%)
        sec_days = {}
        for p in solution:
            k = p['section_id']
            if k not in sec_days: sec_days[k] = {d: 0 for d in valid_days}
            sec_days[k][p['day']] += time_to_min(p['end']) - time_to_min(p['start'])
            
        db_score = 1.0
        if sec_days:
            vars_list = []
            for sec, loads in sec_days.items():
                vals = list(loads.values())
                mean = sum(vals) / len(vals) if vals else 0
                variance = sum((v - mean)**2 for v in vals) / len(vals) if vals else 0
                penalty = min(1.0, variance / 20000.0)
                vars_list.append(1.0 - penalty)
            db_score = sum(vars_list) / len(vars_list)
            
        # 3. Room Stability (20%)
        room_changes = 0
        total_transitions = 0
        for sec, loads in sec_days.items():
            for d in valid_days:
                day_placements = sorted(
                    [p for p in solution if p['section_id'] == sec and p['day'] == d], 
                    key=lambda x: time_to_min(x['start'])
                )
                for i in range(1, len(day_placements)):
                    total_transitions += 1
                    if day_placements[i]['room_id'] != day_placements[i-1]['room_id']:
                        room_changes += 1
        
        rs_score = 1.0 - (room_changes / total_transitions) if total_transitions > 0 else 1.0
        
        final_score = (tc_score * 45) + (db_score * 35) + (rs_score * 20)
        return round(final_score, 1)

    quality_score = compute_quality_score(best_solution, days)
    
    diagnostic_report = {
        'phase': phase,
        'departments': ['JHS'] if phase == 'jhs' else (['SHS'] if phase == 'shs' else ['JHS', 'SHS']),
        'total_failures': best_failed_count,
        'soft_recoveries': sum(1 for r in best_details if isinstance(r, dict) and r.get('soft_attempted')),
        'retry_recovered': _retry_recovered,
        'third_pass_recovered': _third_pass_recovered,
        'fifth_pass_recovered': _fifth_pass_recovered,
        'unresolvable_count': len(_unresolvable),
        'performance': {
            'first_pass_yield_pct': round(((len(target_sections) * len(days) * 8 - first_pass_failures) / max(1, len(target_sections) * len(days) * 8)) * 100, 1),
            'retry_recovery_rate_pct': retry_recovery_rate,
            'solver_time_per_section_ms': round((duration / max(1, len(target_sections))) * 1000, 1),
            'total_duration_s': duration,
            'sections_processed': len(target_sections),
            'quality_score_pct': quality_score
        },
        'breakdown': breakdown,
        'trace': excluded_trace + final_violations_log,  # full structured records — each entry includes reason_raw
        'unresolvable_raw': _unresolvable,
        'best_details_raw': best_details,
        'transient_events_log': transient_events_log,
        'curriculum_audit': audit_records,
        'best_solution': best_solution
    }
    diagnostic_report.update(repair_metrics)
    
    # Serialize conflict_log as JSON for structured UI rendering
    conflict_log_json = _json.dumps(diagnostic_report)
    
    # Save Run
    update_progress(90, "Finalizing and saving to database...")
    if commit:
        school_year = settings.get('school_year', 'S.Y. 2024-2025')
        
        if phase.upper() not in ['JHS', 'SHS']:
            raise ValueError(f"Architectural Rule Violation: ScheduleRun can only be committed with a specific department (JHS or SHS). Received phase: '{phase}'")
            
        ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).update({'is_active': False})
        
        target_run = ScheduleRun(
            duration=duration, conflicts=best_failed_count, 
            conflict_log=conflict_log_json, is_active=True, school_year=school_year,
            department=phase.upper()
        )
        db.session.add(target_run)
        db.session.flush()
        
        for sch in (best_solution or []):
            db.session.add(Schedule(
                section_id=sch.get('section_id'), batch_id=sch.get('batch_id'), 
                subject_id=sch['subject_id'], 
                teacher_id=sch['teacher_id'], room_id=sch['room_id'], 
                day_of_week=sch['day'], start_time=sch.get('start', sch.get('start_time')), 
                end_time=sch.get('end', sch.get('end_time')), run_id=target_run.id,
                is_soft_break_override=sch.get('is_soft_break_override', False)
            ))
        
        # JHS recreation block permanently removed to ensure STRICT SEPARATION and read-only policy.
        
        db.session.commit()
    
    update_progress(100, "Generation Complete!")
    


    # Gate success on zero curriculum deficits: every required session must be placed.
    # A schedule is only "successful" when audit_records is empty (no under-delivered
    # subjects). This is the single authoritative source of truth for completeness.
    _curriculum_complete = bool(best_solution) and not audit_records
    _status_label = "Success" if _curriculum_complete else "Generated with Conflicts"
    diagnostic_report['best_solution'] = best_solution
    


    diagnostic_report['final_allocation_audit'] = final_audit
    diagnostic_report['target_allocation_audit'] = phase1_audit_log
    import json
    with open('debug_best_solution.json', 'w') as f:
        json.dump([p for p in best_solution] if best_solution else [], f, default=str)
    with open('debug_unresolvable.json', 'w') as f:
        json.dump(_unresolvable, f, default=str)
    return _curriculum_complete, duration, best_failed_count, _status_label, diagnostic_report
