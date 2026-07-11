import time
import random
import collections
from datetime import datetime
import uuid
from models import db, Teacher, Classroom, Section, Subject, Setting, Schedule, ScheduleRun

def time_to_min(t_str):
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def min_to_time(m):
    return f"{m//60:02d}:{m%60:02d}"

class VirtualSubject:
    def __init__(self, sub, is_lab, freq):
        self.id = sub.id
        self.name = sub.name
        self.department = sub.department
        self.requires_lab = is_lab
        self.duration_mins = sub.duration_mins
        self.meetings_per_week = freq
        self.grade_level = sub.grade_level
        self.track = sub.track
        self.is_system = sub.is_system

def generate_schedule(phase='all', progress_callback=None, stop_check=None, diagnostic_mode=False, shuffle_sections=False, **kwargs):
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

    start_time_proc = time.time()
    total_timeout = 600 # 10 minutes total limit
    update_progress(5, f"Initializing {phase.upper()} Data...")
    teachers = [t for t in Teacher.query.all() if t is not None and t.name.lower() != 'tba']
    classrooms = [c for c in Classroom.query.all() if c is not None]
    sections = [s for s in Section.query.all() if s is not None]
    subjects = [s for s in Subject.query.all() if s is not None]
    settings = {s.key: s.value for s in Setting.query.all()}
    days = settings.get('active_days', 'Monday,Tuesday,Wednesday,Thursday,Friday').split(',')
    
    # PHASE FILTERING: Determine which sections we are generating for
    if phase == 'jhs':
        target_sections = [s for s in sections if s.department == 'JHS']
    elif phase == 'shs':
        target_sections = [s for s in sections if s.department == 'SHS']
    else:
        target_sections = sections

    # LOCK RULE: Load existing JHS schedules if generating SHS phase
    locked_jhs = []
    if phase == 'shs':
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if active_run:
            locked_jhs = [s for s in Schedule.query.filter_by(run_id=active_run.id).all() if s.section.department == 'JHS']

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
        
        # Base shift config
        if sec.department == 'SHS':
            s_start = time_to_min(settings.get('shs_special_start' if is_special_day else 'shs_start', '07:30' if is_special_day else '07:00'))
            s_end = time_to_min(settings.get('shs_special_end' if is_special_day else 'shs_end', '15:30' if is_special_day else '17:00'))
            if is_special_day:
                breaks = [sh_breaks['SHS_SPECIAL'], sh_breaks['SHS_SPECIAL_LUNCH']]
            else:
                breaks = [sh_breaks['SHS_BREAK'], sh_breaks['SHS_LUNCH']]
        else:
            # Consistent JHS shift detection: default to AM unless PM-only is confirmed
            gl_clean = str(sec.grade_level).upper().replace('GRADE', '').strip()
            is_am_sec = settings.get(f'jhs_am_grade_{gl_clean}') in ['active', 'on']
            is_pm_sec = settings.get(f'jhs_pm_grade_{gl_clean}') in ['active', 'on']
            
            if is_pm_sec and not is_am_sec:
                s_start = time_to_min(settings.get('jhs_special_pm_start' if is_special_day else 'jhs_pm_start', '11:55' if is_special_day else '12:00'))
                s_end = time_to_min(settings.get('jhs_special_pm_end' if is_special_day else 'jhs_pm_end', '16:50' if is_special_day else '18:00'))
                breaks = [sh_breaks['JHS_PM_SPECIAL'] if is_special_day else sh_breaks['JHS_PM']]
            else:
                s_start = time_to_min(settings.get('jhs_special_am_start' if is_special_day else 'jhs_am_start', '07:00' if is_special_day else '06:00'))
                s_end = time_to_min(settings.get('jhs_special_am_end' if is_special_day else 'jhs_am_end', '11:55' if is_special_day else '12:00'))
                breaks = [sh_breaks['JHS_AM_SPECIAL'] if is_special_day else sh_breaks['JHS_AM']]
        spec_dur = int(settings.get(f'{dept.lower()}_special_duration', '40')) if spec_enabled else None
        extra_sub = settings.get(f'{dept.lower()}_special_extra_subject', '').strip() if spec_enabled else None
        
        cfg = {'start': s_start, 'end': s_end, 'breaks': breaks, 'is_special': is_special_day, 'spec_dur': spec_dur, 'extra_sub': extra_sub}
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
            
        # Strict SSOT Validation Layer
        if sub.id not in sem1_ids and sub.id not in sem2_ids:
            return False, f"MISSING_SEMESTER_MAPPING_ERROR: Subject '{sub.name}' (ID: {sub.id}) is not mapped to SEM1 or SEM2 in curriculum_config.json. Please update configuration."
            
        # Active Semester Filtering is bypassed to load all subjects together
        return True, None

    # Prepare Section-Subject Requirements
    sections_requirements = {}
    for sec in target_sections:
        if sec is None: continue
        reqs = []
        dept = sec.department
        spec_extra_name = settings.get(f'{dept.lower()}_special_extra_subject', '').strip()
        
        for sub in subjects:
            if sub is None: continue
            if sub.department == dept:
                # 0. SEMESTER SCOPE FILTER
                is_valid, err_msg = check_subject_semester(sub, active_semester)
                if err_msg:
                    raise RuntimeError(err_msg)
                if not is_valid:
                    continue
                    
                # Normal match
                if gl_match(sec.grade_level, sub.grade_level):
                    if dept != 'SHS' or track_match(sec.track, sub.track):
                        # Filter out the "Extra" subject from regular pool if it exists
                        if sub.name.strip() != spec_extra_name:
                            if getattr(sub, 'requires_lab', False):
                                lec_count = getattr(sub, 'lecture_sessions', 0)
                                lab_count = getattr(sub, 'lab_sessions', 0)
                                if lec_count > 0:
                                    reqs.append(VirtualSubject(sub, False, lec_count))
                                if lab_count > 0:
                                    reqs.append(VirtualSubject(sub, True, lab_count))
                                # Fallback if data hasn't been migrated correctly
                                if lec_count == 0 and lab_count == 0 and sub.meetings_per_week > 0:
                                    reqs.append(VirtualSubject(sub, True, sub.meetings_per_week))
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
    def _earliest_valid_slot(from_cursor, dur, shift_end, breaks):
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

    # FORWARD CHECK: After tentatively assigning a slot, verify that every remaining
    # subject still has at least one eligible teacher with a free slot in the remaining
    # shift window. If any remaining subject is already doomed, prune this branch.
    def _forward_check(remaining_subs, day, after_cursor, t_busy, r_busy, sub_to_teachers, cfg, sec, diagnostics=None):
        next_cursor = after_cursor
        # Walk through remaining subjects in their priority order and check viability
        for rs in remaining_subs:
            rs_dur = cfg['spec_dur'] if cfg['is_special'] else rs.duration_mins
            # Find the earliest window this remaining subject could occupy
            earliest = _earliest_valid_slot(next_cursor, rs_dur, cfg['end'], cfg['breaks'])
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
                    scan += 5
                if has_viable_teacher:
                    break
            
            if not has_viable_teacher:
                if diagnostics is not None: diagnostics['classification'] = "Forward check pruning (Teachers busy)"
                return False  # No teacher can serve this remaining subject — prune
        
        return True  # All remaining subjects still have viable assignments

    # --- Backtracking Logic ---
    def solve_day_sequence(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, soft_tolerances=None, best_partial=None, current_path=None, teacher_global_demand=None):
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
            for b_start, b_end in cfg['breaks']:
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
        STRUCTURAL_SUBJECTS = {'MATH', 'MATHEMATICS', 'ENGLISH', 'SCIENCE', 'FILIPINO', 'TLE', 'MAPEH'}

        def _live_domain_size(s):
            s_dur = cfg['spec_dur'] if cfg['is_special'] else s.duration_mins
            if _earliest_valid_slot(cursor, s_dur, cfg['end'], cfg['breaks']) is None:
                return 0  # Doomed regardless of teachers

            viable = 0
            for t in sub_to_teachers.get(s.id, []):
                if t is None: continue
                used_mins = len(t_busy[t.id][day]) * 5
                if used_mins + s_dur > t.max_hours_per_day:
                    continue
                scan = cursor
                while scan + s_dur <= cfg['end']:
                    candidate = set(range(scan, scan + s_dur, 5))
                    if candidate.isdisjoint(t_busy[t.id][day]):
                        viable += 1
                        break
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
                               for b_s, b_e in cfg['breaks'])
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

            return structural_bonus + duration_weight + domain_weight

        sorted_subs = sorted(remaining_subs, key=_mrv_sort_key)
        idx_list = [remaining_subs.index(s) for s in sorted_subs]

        # 2. ATTEMPT PLACEMENT AT CURRENT CURSOR
        for i in idx_list:
            sub = remaining_subs[i]
            if sec.name == 'J34' and 'Values' in sub.name and day == 'Friday':
                for t_name in ['SixtyTwo', 'SixtyThree', 'SixtyFour']:
                    t_id = next((t.id for t in teachers if t.name == t_name), None)
                    if t_id and t_id in t_busy:
                        with open('trace_wed_thu.txt', 'a') as f:
                            f.write(f"Teacher {t_name} busy Wed: {t_busy[t_id].get('Wednesday', set())}\n")
                            f.write(f"Teacher {t_name} busy Thu: {t_busy[t_id].get('Thursday', set())}\n")
            if diagnostics is not None:
                diagnostics['subject'] = sub.name
            dur = cfg['spec_dur'] if cfg['is_special'] else sub.duration_mins
            
            overlaps_break = any(not (cursor + dur <= b_s or cursor >= b_e) for b_s, b_e in cfg['breaks'])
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
                
                return eliminations + load_tiebreak + scarcity_penalty
            
            c_teachers = sorted([t for t in sub_to_teachers.get(sub.id, []) if t is not None], key=_lcv_teacher_score)
            if not c_teachers and diagnostics is not None:
                diagnostics['classification'] = "Insufficient or missing teachers"
                diagnostics['subject'] = sub.name
            
            if sub.requires_lab:
                c_rooms = [r for r in classrooms if r.room_type == 'Laboratory' and r.building in [sec.department, 'Both']]
            else:
                c_rooms = [r for r in classrooms if r.id == sec.room_id] if sec.room_id else []

            slots = set(range(cursor, cursor + dur, 5))
            for t in c_teachers:
                if not slots.isdisjoint(t_busy[t.id][day]): 
                    if diagnostics is not None: diagnostics['classification'] = "TEACHER FAILURE: Schedule Conflict"
                    continue
                
                load_ok = (len(t_busy[t.id][day]) * 5 + dur) <= (t.max_hours_per_day)
                stay_ok = True
                if t_busy[t.id][day]:
                    f_s = min(t_busy[t.id][day])
                    l_e = max(t_busy[t.id][day]) + 5
                    stay_ok = (max(l_e, cursor + dur) - min(f_s, cursor)) <= (t.stay_window_hours)
                
                if not (load_ok and stay_ok):
                    if soft_tolerances:
                        sw_grace = soft_tolerances.get('stay_window_grace_mins', 0)
                        load_grace = soft_tolerances.get('load_grace_mins', 0)
                        soft_load_ok = (len(t_busy[t.id][day]) * 5 + dur) <= (t.max_hours_per_day + load_grace)
                        soft_stay_ok = True
                        if t_busy[t.id][day]:
                            f_s = min(t_busy[t.id][day])
                            l_e = max(t_busy[t.id][day]) + 5
                            soft_stay_ok = (max(l_e, cursor + dur) - min(f_s, cursor)) <= (t.stay_window_hours + sw_grace)
                        if not (soft_load_ok and soft_stay_ok):
                            if diagnostics is not None: diagnostics['classification'] = f"TEACHER FAILURE: Load utilization prevents placement. Load OK: {load_ok}, Stay OK: {stay_ok}"
                            continue
                        _soft_penalty = (0 if load_ok else 1) + (0 if stay_ok else 1)
                    else:
                        if diagnostics is not None: diagnostics['classification'] = f"TEACHER FAILURE: Load utilization prevents placement. Load OK: {load_ok}, Stay OK: {stay_ok}"
                        continue
                else:
                    _soft_penalty = 0
                
                if not c_rooms:
                    if diagnostics is not None: diagnostics['classification'] = "Room unavailable (No matching room)"
                    continue

                for r in c_rooms:
                    if not slots.isdisjoint(r_busy[r.id][day]): 
                        if diagnostics is not None: diagnostics['classification'] = f"ROOM FAILURE: Required type '{'Laboratory' if sub.requires_lab else 'Standard'}'. Available: {len(c_rooms)}. Conflicts prevent assignment."
                        continue

                    t_busy[t.id][day].update(slots)
                    r_busy[r.id][day].update(slots)
                    
                    slot_entry = {
                        'section_id': sec.id, 'subject_id': sub.id, 'teacher_id': t.id, 'room_id': r.id, 
                        'day': day, 'start': min_to_time(cursor), 'end': min_to_time(cursor + dur),
                        'is_soft_break_override': False
                    }
                    if _soft_penalty:
                        slot_entry['_soft_penalty'] = _soft_penalty
                    
                    future_subs = remaining_subs[:i] + remaining_subs[i+1:]
                    if future_subs and not _forward_check(future_subs, day, cursor + dur, t_busy, r_busy, sub_to_teachers, cfg, sec, diagnostics):
                        t_busy[t.id][day].difference_update(slots)
                        r_busy[r.id][day].difference_update(slots)
                        continue
                    
                    res = solve_day_sequence(sec, day, cursor + dur, future_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, soft_tolerances, best_partial, current_path + [slot_entry], teacher_global_demand)
                    if res is not None:
                        return [slot_entry] + res
                    
                    t_busy[t.id][day].difference_update(slots)
                    r_busy[r.id][day].difference_update(slots)

        # 3. SLIDING CURSOR
        slack = (cfg['end'] - cursor) - total_dur
        if slack >= 5:
            return solve_day_sequence(sec, day, cursor + 5, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, soft_tolerances, best_partial, current_path, teacher_global_demand)
        else:
            if diagnostics is not None and not diagnostics.get('classification'):
                diagnostics['classification'] = "Zero-slack shift saturation"
                diagnostics['remaining_shift_cap'] = cfg['end'] - cursor
                diagnostics['required_duration'] = total_dur
            return None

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

    # Single Deterministic Pass (Minimum Working Model)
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
            
        current_sch, current_failed = [], []
        t_busy = {t.id: {d: set() for d in days} for t in teachers}
        r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        diagnostics_trace = []

        if phase == 'shs' and locked_jhs:
            for l_s in locked_jhs:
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

        shuffled_sections = sorted(target_sections, key=get_hierarchy_keys)
        if shuffle_sections:
            random.shuffle(shuffled_sections)
            
        for sec in shuffled_sections:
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
                eligible = teachers_by_sub_gl[s.id][str(sec.grade_level)]
                if eligible:
                    def teacher_rank(t):
                        busy_slots = sum(len(t_busy[t.id][d]) for d in days)
                        penalty = 0 if gl_match(str(sec.grade_level), t.grade_levels) else 100000
                        return busy_slots + penalty + random.uniform(0, 0.1)
                    
                    sec_teachers_map[s.id] = sorted(eligible, key=teacher_rank)
                    valid_sec_subs.append(s)
                else:
                    sec_teachers_map[s.id] = []
                    # 1. PRE-SCHEDULER CHECK: Missing Teacher Configuration
                    if diagnostic_mode:
                        req_secs = sum(1 for sx in target_sections if sx.department == s.department and gl_match(str(sx.grade_level), s.grade_level) and (sx.department != 'SHS' or track_match(sx.track, getattr(s, 'track', ''))))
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
            
            from copy import deepcopy
            backup_t_busy = {t_id: {d: set(t_busy[t_id][d]) for d in days} for t_id in t_busy}
            backup_r_busy = {r_id: {d: set(r_busy[r_id][d]) for d in days} for r_id in r_busy}
            backup_sch = list(current_sch)
            backup_failed = list(current_failed)
            
            locked_teacher_idx = {s.id: 0 for s in sec_subs}
            
            while True:
                locked_sec_teachers_map = {}
                for s in sec_subs:
                    original_list = sec_teachers_map[s.id]
                    idx = locked_teacher_idx[s.id]
                    if idx < len(original_list):
                        locked_sec_teachers_map[s.id] = [original_list[idx]]
                    else:
                        locked_sec_teachers_map[s.id] = []
                
                dynamic_days_pools = {d: [] for d in days}
                sorted_subs = sorted(list(sec_subs), key=lambda s: -(s.duration_mins * s.meetings_per_week))
                
                local_failed = []
                for s in sorted_subs:
                    freq = s.meetings_per_week
                    eligible_for_s = locked_sec_teachers_map.get(s.id, [])
                    for _ in range(freq):
                        best_day = None
                        best_score = float('inf')
                        for d in days:
                            cfg_temp = get_section_day_config(sec, d)
                            current_day_dur = sum(cfg_temp['spec_dur'] if cfg_temp['is_special'] else sub.duration_mins for sub in dynamic_days_pools[d])
                            dist_penalty = dynamic_days_pools[d].count(s) * 1000
                            dur_penalty = current_day_dur / 60.0
                            break_mins = sum((b_end - b_start) for b_start, b_end in cfg_temp['breaks'])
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
                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200
    
                            score = dist_penalty + dur_penalty + cap_penalty + teacher_sat_penalty
                            if score < best_score:
                                best_score = score
                                best_day = d
                        dynamic_days_pools[best_day].append(s)
    
                # 3. PRE-SCHEDULER CHECK: Proactive ZERO_SLACK Trimming
                for d in days:
                    cfg_temp = get_section_day_config(sec, d)
                    break_mins = sum((b_end - b_start) for b_start, b_end in cfg_temp['breaks'])
                    shift_capacity = (cfg_temp['end'] - cfg_temp['start']) - break_mins
                    if cfg_temp['is_special'] and cfg_temp['extra_sub']:
                        shift_capacity -= cfg_temp['spec_dur']
                    
                    # While the day is overpacked, trim subjects
                    while sum(cfg_temp['spec_dur'] if cfg_temp['is_special'] else sub.duration_mins for sub in dynamic_days_pools[d]) > shift_capacity:
                        # Sort logic: Core subject protection first, then longest-duration.
                        # This means we pop (trim) the LAST element: which should be Non-core, shortest duration.
                        def trim_sort_key(s):
                            is_structural = 0 if s.name.upper() in {'MATH', 'MATHEMATICS', 'ENGLISH', 'SCIENCE', 'FILIPINO', 'TLE', 'MAPEH'} else 1
                            return (is_structural, -(cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins))
                        
                        dynamic_days_pools[d].sort(key=trim_sort_key)
                        trimmed_sub = dynamic_days_pools[d].pop() # pops the least protected
                        eff_dur = cfg_temp['spec_dur'] if cfg_temp['is_special'] else trimmed_sub.duration_mins
                        
                        local_failed.append({
                            'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 
                            'day': d, 'reason_code': 'PRE_EMPTIVE_ZERO_SLACK', 
                            'reason': f"CAPACITY FAILURE: Shift '{d}' overpacked by {(sum(cfg_temp['spec_dur'] if cfg_temp['is_special'] else sub.duration_mins for sub in dynamic_days_pools[d]) + eff_dur) - shift_capacity}m. Trimmed '{trimmed_sub.name}' ({eff_dur}m) to fit {shift_capacity}m limit." if diagnostic_mode else 'Subject trimmed pre-emptively to fit physical shift constraints',
                            'reason_raw': 'Subject trimmed pre-emptively to fit physical shift constraints',
                            'subject': trimmed_sub.name, 'needs_mins': eff_dur, 'avail_mins': shift_capacity, 'soft_attempted': False
                        })
    
                for d in days:
                    cfg = get_section_day_config(sec, d)
                    daily_pool = dynamic_days_pools[d]
                    
                    pinned_slots = []
                    hard_conflict_failed = False
                    
                    if cfg['is_special'] and cfg['extra_sub']:
                        extra_obj = next((s for s in subjects if s.name.strip() == cfg['extra_sub'] and s.department == sec.department), None)
                        if extra_obj:
                            pos = settings.get(f'{sec.department.lower()}_special_position', 'first')
                            force_t = settings.get(f'{sec.department.lower()}_special_teacher', 'adviser')
                            
                            target_t = None
                            if force_t == 'adviser':
                                target_t = Teacher.query.get(sec.adviser_id) if sec.adviser_id else None
                            else:
                                target_t = Teacher.query.get(int(force_t)) if force_t.isdigit() else None
                            
                            sec_teachers_map[extra_obj.id] = [target_t] if target_t else []
                            locked_sec_teachers_map[extra_obj.id] = [target_t] if target_t else []
                            
                            dur = cfg['spec_dur']
                            
                            # Determine actual valid pin window
                            if pos == 'first':
                                pin_start = _earliest_valid_slot(cfg['start'], dur, cfg['end'], cfg['breaks'])
                                if pin_start is None:
                                    hard_conflict_failed = True
                                else:
                                    pin_end = pin_start + dur
                                    cfg['start'] = pin_end # Truncate remaining shift
                            else:
                                pin_start = _latest_valid_slot(dur, cfg['start'], cfg['end'], cfg['breaks'])
                                if pin_start is None:
                                    hard_conflict_failed = True
                                else:
                                    pin_end = pin_start + dur
                                    cfg['end'] = pin_start # Truncate remaining shift
                                    
                            
                                if sec.name == 'J27' and d == 'Friday':
                                    print(f'J27 Homeroom check: target_t={target_t.id if target_t else None}, r_obj={r_obj.id if r_obj else None}')
                                    print(f'slots: {slots}')
                                    print(f't_busy disjoint? {slots.isdisjoint(t_busy.get(target_t.id, {}).get(d, set())) if target_t else True}')
                                    print(f'r_busy disjoint? {slots.isdisjoint(r_busy.get(r_obj.id, {}).get(d, set())) if r_obj else True}')
                                    print(f'hard_conflict_failed: {hard_conflict_failed}')
                                if not hard_conflict_failed:
                                slots = set(range(pin_start, pin_end, 5))
                                
                                # Hard conflict check
                                if target_t and not slots.isdisjoint(t_busy.get(target_t.id, {}).get(d, set())):
                                    hard_conflict_failed = True
                                
                                # Room check (optional if no room, but we assign room if valid)
                                r_obj = next((r for r in classrooms if r.id == sec.room_id), None) if sec.room_id else None
                                if r_obj and not slots.isdisjoint(r_busy.get(r_obj.id, {}).get(d, set())):
                                    hard_conflict_failed = True
                                
                                
                                if sec.name == 'J27' and d == 'Friday':
                                    print(f'J27 Homeroom check: target_t={target_t.id if target_t else None}, r_obj={r_obj.id if r_obj else None}')
                                    print(f'slots: {slots}')
                                    print(f't_busy disjoint? {slots.isdisjoint(t_busy.get(target_t.id, {}).get(d, set())) if target_t else True}')
                                    print(f'r_busy disjoint? {slots.isdisjoint(r_busy.get(r_obj.id, {}).get(d, set())) if r_obj else True}')
                                    print(f'hard_conflict_failed: {hard_conflict_failed}')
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
                                        'end': min_to_time(pin_end)
                                    })
                                    
                                    # Remove from daily_pool so solver doesn't touch it
                                    if extra_obj in daily_pool:
                                        daily_pool.remove(extra_obj)
                    
                    if hard_conflict_failed:
                        local_failed.append({
                            'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level),
                            'day': d, 'reason_code': 'SPECIAL_PIN_FAILED',
                            'reason': f"Hard conflict: Could not pin {extra_obj.name} to {pos} slot on {d}",
                            'reason_raw': 'Hard conflict during Special Mode pinning',
                            'subject': extra_obj.name, 'needs_mins': dur, 'avail_mins': 0, 'soft_attempted': False
                        })
                        continue # Abort this day

                    def get_scarcity(s_id):
                        return len(teachers_by_sub_gl.get(s_id, {}).get(str(sec.grade_level), []))
                    rng = random.Random(sec.id + hash(d))
                    daily_pool.sort(key=lambda s: (get_scarcity(s.id), rng.random()))
    
                    diag = {}
                    best_partial_hard = {'path': [], 'diagnostics': {}}
                    day_res = solve_day_sequence(sec, d, cfg['start'], daily_pool, t_busy, r_busy, cfg, locked_sec_teachers_map, time.time(), diagnostics=diag, best_partial=best_partial_hard, teacher_global_demand=teacher_global_demand)
                    
                    if day_res is not None:
                        if pinned_slots:
                            if pos == 'first':
                                day_res = pinned_slots + day_res
                            else:
                                day_res = day_res + pinned_slots
                    else:
                        SOFT_TOLERANCES = {'stay_window_grace_mins': 30, 'load_grace_mins': 40}
                        diag_soft = {}
                        best_partial_soft = {'path': [], 'diagnostics': {}}
                        day_res = solve_day_sequence(sec, d, cfg['start'], daily_pool, t_busy, r_busy, cfg, locked_sec_teachers_map, time.time(), diagnostics=diag_soft, soft_tolerances=SOFT_TOLERANCES, best_partial=best_partial_soft, teacher_global_demand=teacher_global_demand)
                        
                        if day_res is None:
                            if len(best_partial_soft['path']) > len(best_partial_hard['path']):
                                chosen_partial = best_partial_soft
                            else:
                                chosen_partial = best_partial_hard
                                
                            if chosen_partial['path']:
                                day_res = chosen_partial['path']
                                if pinned_slots:
                                    if pos == 'first':
                                        day_res = pinned_slots + day_res
                                    else:
                                        day_res = day_res + pinned_slots
                                        
                                placed_sub_ids = {s['subject_id'] for s in day_res}
                                for sub in [sub for sub in daily_pool if sub.id not in placed_sub_ids]:
                                    if diagnostic_mode:
                                        raw_reason = chosen_partial['diagnostics'].get('classification', 'Unknown failure')
                                        reason_mapped = 'UNRESOLVED_CONFLICT'
                                        if 'forward check' in raw_reason.lower(): reason_mapped = 'FORWARD_CHECK_PRUNE'
                                        elif 'teacher' in raw_reason.lower() or 'load/stay' in raw_reason.lower(): reason_mapped = 'TEACHER_EXHAUSTED'
                                        elif 'room' in raw_reason.lower(): reason_mapped = 'ROOM_UNAVAILABLE'
                                        elif 'saturation' in raw_reason.lower() or 'zero-slack' in raw_reason.lower(): reason_mapped = 'ZERO_SLACK'
                                        elif 'overload' in raw_reason.lower() or 'unavailable' in raw_reason.lower(): reason_mapped = 'OVERLOADED'
                                        elif 'timeout' in raw_reason.lower(): reason_mapped = 'TIMEOUT'
                                        local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': chosen_partial['diagnostics'].get('classification', raw_reason), 'subject': sub.name, 'needs_mins': chosen_partial['diagnostics'].get('required_duration', ''), 'avail_mins': chosen_partial['diagnostics'].get('remaining_shift_cap', ''), 'soft_attempted': True})
                                for placement in day_res:
                                    start_min, end_min = time_to_min(placement['start']), time_to_min(placement['end'])
                                    slots = set(range(start_min, end_min, 5))
                                    t_busy[placement['teacher_id']][d].update(slots)
                                    r_busy[placement['room_id']][d].update(slots)
                            else:
                                raw_reason = diag_soft.get('classification', diag.get('classification', 'Unknown failure'))
                                reason_mapped = "UNRESOLVED_CONFLICT"
                                if 'forward check' in raw_reason.lower(): reason_mapped = 'FORWARD_CHECK_PRUNE'
                                elif 'teacher' in raw_reason.lower() or 'load/stay' in raw_reason.lower(): reason_mapped = 'TEACHER_EXHAUSTED'
                                elif 'room' in raw_reason.lower(): reason_mapped = 'ROOM_UNAVAILABLE'
                                elif 'saturation' in raw_reason.lower() or 'zero-slack' in raw_reason.lower(): reason_mapped = 'ZERO_SLACK'
                                elif 'overload' in raw_reason.lower() or 'unavailable' in raw_reason.lower(): reason_mapped = 'OVERLOADED'
                                elif 'timeout' in raw_reason.lower(): reason_mapped = 'TIMEOUT'
                                local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': diag_soft.get('classification', diag.get('classification', raw_reason)), 'subject': diag_soft.get('subject', diag.get('subject', '')), 'needs_mins': diag_soft.get('required_duration', diag.get('required_duration', '')), 'avail_mins': diag_soft.get('remaining_shift_cap', diag.get('remaining_shift_cap', '')), 'soft_attempted': True})
                                continue
                    
                    if day_res is not None: 
                        current_sch.extend(day_res)

                # --- END OF DAY LOOPS FOR ATTEMPT ---
                teacher_failed_subs = [r['subject'] for r in local_failed if r.get('reason_code') in ('TEACHER_EXHAUSTED', 'UNRESOLVED_CONFLICT', 'FORWARD_CHECK_PRUNE')]
                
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

        if len(current_failed) < best_failed_count:
            best_solution, best_failed_count, best_details = current_sch, len(current_failed), list(current_failed)
            if best_failed_count == 0: break

    # --- SECOND-PASS RETRY: Last-Section Ordering Artifact Fix ---
    # Sections evaluated last in the hierarchy absorb residual slot fragmentation
    # from earlier sections, causing TEACHER_EXHAUSTED even when teachers still have
    # free capacity. This pass re-evaluates those sections with a fresh global state.
    teacher_exhausted_fails = [
        r for r in best_details
        if isinstance(r, dict) and r.get('reason_code') == 'TEACHER_EXHAUSTED'
    ]
    if teacher_exhausted_fails and best_solution:
        # Reconstruct accurate global t_busy / r_busy from the committed best_solution
        retry_t_busy = {t.id: {d: set() for d in days} for t in teachers}
        retry_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        for placement in best_solution:
            s_min = time_to_min(placement['start'])
            e_min = time_to_min(placement['end'])
            slots  = set(range(s_min, e_min, 5))
            retry_t_busy[placement['teacher_id']][placement['day']].update(slots)
            retry_r_busy[placement['room_id']][placement['day']].update(slots)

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
                eligible = teachers_by_sub_gl.get(sub_obj.id, {}).get(str(sec_obj.grade_level), [])
                if eligible:
                    def _retry_teacher_rank(t, _day=day):
                        busy = len(retry_t_busy[t.id][_day]) * 5
                        penalty = 0 if gl_match(str(sec_obj.grade_level), t.grade_levels) else 100000
                        return busy + penalty
                    retry_sec_teachers_map[sub_obj.id] = sorted(eligible, key=_retry_teacher_rank)
                else:
                    retry_sec_teachers_map[sub_obj.id] = []

            # Build the pool of failed subjects for this day
            retry_pool = [sub_obj for sub_obj in subjects if sub_obj.name in sub_names and sub_obj.id in retry_sec_teachers_map]

            if not retry_pool:
                still_failed.extend([r for r in teacher_exhausted_fails
                                      if r['section'] == sec_name and r['day'] == day])
                continue

            retry_diag = {}
            retry_best  = {'path': [], 'diagnostics': {}}
            retry_result = solve_day_sequence(
                sec_obj, day, cfg['start'], retry_pool,
                retry_t_busy, retry_r_busy, cfg, retry_sec_teachers_map,
                time.time(), diagnostics=retry_diag, best_partial=retry_best,
                teacher_global_demand=teacher_global_demand
            )

            if retry_result is not None and len(retry_result) == len(retry_pool):
                # Full recovery — commit these placements
                for placement in retry_result:
                    s_min = time_to_min(placement['start'])
                    e_min = time_to_min(placement['end'])
                    slots  = set(range(s_min, e_min, 5))
                    retry_t_busy[placement['teacher_id']][placement['day']].update(slots)
                    retry_r_busy[placement['room_id']][placement['day']].update(slots)
                newly_placed.extend(retry_result)
            else:
                # Retry did not fully resolve — keep as failed
                still_failed.extend([r for r in teacher_exhausted_fails
                                      if r['section'] == sec_name and r['day'] == day])

        if newly_placed:
            best_solution = best_solution + newly_placed
            # Remove resolved entries from best_details, keep unresolved ones
            resolved_keys = {(p['section_id'], p['subject_id'], p['day']) for p in newly_placed}
            best_details  = [
                r for r in best_details
                if not (isinstance(r, dict)
                        and r.get('reason_code') == 'TEACHER_EXHAUSTED'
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


    # Audits the final best_solution to ensure all sections meet their required weekly frequencies
    audit_records = []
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
            for sub in sec_reqs:
                required = sub.meetings_per_week
                actual = placed_counts.get(sec.id, {}).get(sub.id, 0)
                if actual < required:
                    audit_records.append({
                        'section': sec.name,
                        'dept': sec.department,
                        'grade': str(sec.grade_level),
                        'subject': sub.name,
                        'required': required,
                        'actual': actual,
                        'deficit': required - actual,
                        'status': 'UNDER_DELIVERED'
                    })

    # Build structured diagnostic report from best_details (list of failure_record dicts)
    import json as _json
    breakdown = {}
    for rec in best_details:
        code = rec.get('reason_code', 'UNRESOLVED_CONFLICT') if isinstance(rec, dict) else 'UNRESOLVED_CONFLICT'
        breakdown[code] = breakdown.get(code, 0) + 1
    
    duration = round(time.time() - start_time_proc, 4)
    first_pass_failures = best_failed_count + _retry_recovered
    retry_recovery_rate = round((_retry_recovered / first_pass_failures * 100), 1) if first_pass_failures > 0 else 100.0
    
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
        'total_failures': best_failed_count,
        'soft_recoveries': sum(1 for r in best_details if isinstance(r, dict) and r.get('soft_attempted')),
        'retry_recovered': _retry_recovered,
        'performance': {
            'first_pass_yield_pct': round(((len(target_sections) * len(days) * 8 - first_pass_failures) / max(1, len(target_sections) * len(days) * 8)) * 100, 1),
            'retry_recovery_rate_pct': retry_recovery_rate,
            'solver_time_per_section_ms': round((duration / max(1, len(target_sections))) * 1000, 1),
            'total_duration_s': duration,
            'sections_processed': len(target_sections),
            'quality_score_pct': quality_score
        },
        'breakdown': breakdown,
        'trace': best_details,  # full structured records — each entry includes reason_raw
        'curriculum_audit': audit_records
    }
    
    # Serialize conflict_log as JSON for structured UI rendering
    conflict_log_json = _json.dumps(diagnostic_report)
    
    # Save Run
    update_progress(90, "Finalizing and saving to database...")
    if commit:
        school_year = settings.get('school_year', 'S.Y. 2024-2025')
        ScheduleRun.query.update({ScheduleRun.is_active: False})
        
        new_run = ScheduleRun(
            duration=duration, conflicts=best_failed_count, 
            conflict_log=conflict_log_json, is_active=True, school_year=school_year
        )
        db.session.add(new_run)
        db.session.flush()
        
        for sch in (best_solution or []):
            db.session.add(Schedule(
                section_id=sch['section_id'], subject_id=sch['subject_id'], 
                teacher_id=sch['teacher_id'], room_id=sch['room_id'], 
                day_of_week=sch['day'], start_time=sch['start'], 
                end_time=sch['end'], run_id=new_run.id,
                is_soft_break_override=sch.get('is_soft_break_override', False)
            ))
        
        # LOCK RULE: Preserve JHS assignments in the new unified run if in SHS phase
        if phase == 'shs' and locked_jhs:
            for l_s in locked_jhs:
                db.session.add(Schedule(
                    section_id=l_s.section_id, subject_id=l_s.subject_id,
                    teacher_id=l_s.teacher_id, room_id=l_s.room_id,
                    day_of_week=l_s.day_of_week, start_time=l_s.start_time,
                    end_time=l_s.end_time, run_id=new_run.id
                ))
        
        db.session.commit()
    
    update_progress(100, "Generation Complete!")
    return (best_failed_count == 0), duration, best_failed_count, "Success" if best_failed_count == 0 else "Partial", diagnostic_report
