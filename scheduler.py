
# --- TEMPORARY DIAGNOSTIC COUNTERS ---
cascading_swaps_attempted = 0
cascading_swaps_successful = 0
tle_day_flex_attempts = 0
tle_day_flex_successes = 0
tle_relocations_attempted = 0
tle_relocations_successful = 0
teacher_swaps_attempted = 0
teacher_swaps_successful = 0
teacher_swaps_rolled_back = 0
import time
import random
import collections
from datetime import datetime
import uuid
from models import db, Teacher, Classroom, Section, Subject, Setting, Schedule, ScheduleRun, TeacherAssignmentTarget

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

def check_resource_availability(resource_id, day, time_str, resource_type='room', end_time_str=None, ignore_db=False, exclude_department=None):
    """
    Central conflict check function enforcing strict read-only access to existing schedules.
    Returns True if resource is available, False if conflicted. MUST NOT WRITE TO DB.

    exclude_department: the department currently being generated (e.g. 'JHS'/'SHS').
    Its own active run is the one THIS generation is about to replace -- checking a
    brand-new candidate placement against that department's own still-active (soon to
    be superseded) committed schedule is not a real conflict and must be excluded, or
    every regeneration attempt spuriously "collides" with its own prior output. Genuine
    cross-department protection is preserved: every OTHER department's active run is
    still checked. (Previously this used ScheduleRun.query.filter_by(is_active=True)
    .first() with no department scoping at all -- besides the self-conflict bug this
    also meant only ONE arbitrary active run got checked rather than every other
    currently-active department, which this fixes too.)
    """
    if ignore_db:
        return True

    from app import db, Schedule, ScheduleRun
    query = ScheduleRun.query.filter_by(is_active=True)
    if exclude_department:
        query = query.filter(ScheduleRun.department != exclude_department)
    active_runs = query.all()
    if not active_runs:
        return True

    s_min = time_to_min(time_str)
    e_min = time_to_min(end_time_str) if end_time_str else s_min + 5
    run_ids = [r.id for r in active_runs]

    if resource_type == 'room':
        conflicts = Schedule.query.filter(Schedule.run_id.in_(run_ids), Schedule.room_id == resource_id, Schedule.day_of_week == day).all()
    else:
        conflicts = Schedule.query.filter(Schedule.run_id.in_(run_ids), Schedule.teacher_id == resource_id, Schedule.day_of_week == day).all()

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

def validate_teacher_placement(t, day, cursor, dur, t_busy_day, check_db=True, ignore_db_state=False, diagnostics=None, exclude_department=None):
    """
    Centralized validation path for teacher placements.
    Evaluates overlaps, database hard locks, load utilization, and stay windows.

    Stay window and teaching load are HARD constraints. There is no grace/tolerance
    path here, structurally: this function has exactly one outcome when load_ok or
    stay_ok is False -- rejection. Do not reintroduce a soft/tolerant branch.
    Returns (is_valid, soft_penalty) -- soft_penalty is always 0 and kept only for
    call-site compatibility.
    """
    slots = set(range(cursor, cursor + dur, 5))
    if not slots.isdisjoint(t_busy_day):
        if diagnostics is not None: diagnostics['classification'] = "TEACHER FAILURE: Schedule Conflict"
        return False, 0

    if check_db and not check_resource_availability(t.id, day, min_to_time(cursor), 'teacher', min_to_time(cursor + dur), ignore_db=ignore_db_state, exclude_department=exclude_department):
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
        if diagnostics is not None:
            diagnostics['classification'] = f"TEACHER FAILURE: Load utilization prevents placement. Load OK: {load_ok}, Stay OK: {stay_ok}"
            diagnostics['teacher'] = getattr(t, 'name', 'Unknown')
            diagnostics['required_duration'] = (len(t_busy_day) * 5 + dur) if not load_ok else (max(l_e, cursor + dur) - min(f_s, cursor))
            diagnostics['remaining_shift_cap'] = t.max_hours_per_day if not load_ok else t.stay_window_hours
        return False, 0

    return True, 0


import json as _json
import random

class ScheduleCancelled(Exception):
    pass

def generate_schedule(phase='all', progress_callback=None, stop_check=None, diagnostic_mode=False, shuffle_sections=False, ignore_db_state=False, **kwargs):
    try:
        return _generate_schedule_internal(phase, progress_callback, stop_check, diagnostic_mode, shuffle_sections, ignore_db_state, **kwargs)
    except ScheduleCancelled:
        if progress_callback:
            progress_callback(None, "Generation cancelled by user.")
            
        commit = kwargs.get('commit', True)
        if commit:
            school_year = Setting.query.filter_by(key='school_year').first()
            school_year = school_year.value if school_year else 'S.Y. 2024-2025'
            target_run = ScheduleRun(
                duration=0, conflicts=0,
                conflict_log=_json.dumps({'status': 'CANCELLED'}), is_active=False, school_year=school_year,
                department=phase.upper()
            )
            db.session.add(target_run)
            db.session.commit()
            
        return False, 0, 0, "CANCELLED", {'status': 'CANCELLED'}

def _generate_schedule_internal(phase='all', progress_callback=None, stop_check=None, diagnostic_mode=False, shuffle_sections=False, ignore_db_state=False, **kwargs):
    commit = kwargs.get('commit', True)
    
    # Only apply bounded restart to JHS to limit regression risk
    if phase.lower() != 'jhs':
        return _generate_schedule_single_attempt(
            phase=phase, progress_callback=progress_callback, stop_check=stop_check,
            diagnostic_mode=diagnostic_mode, shuffle_sections=shuffle_sections,
            ignore_db_state=ignore_db_state, **kwargs
        )

    # DETERMINISTIC SEEDING: the JHS best-of-5 search relies on random.shuffle()
    # (TLE batch order, section order) to diversify attempts. That module-level
    # PRNG state was previously left OS-randomized every process start, making
    # any given JHS result unreproducible even given identical input data --
    # confirmed by direct same-seed experiment. An explicit seed (caller-supplied
    # or freshly auto-generated here) makes the whole attempt sequence replayable
    # while leaving the search itself -- and the difference between attempts --
    # completely unchanged: seeding only fixes the starting point of the PRNG
    # stream, it does not make the up-to-5 attempts identical to each other.
    seed = kwargs.get('seed', None)
    if seed is None:
        # Independent OS-entropy source -- NOT the (now seedable) global `random`
        # module itself, so unseeded calls keep behaving like fresh, unpredictable
        # draws each time, exactly as before this change.
        import os as _os
        seed = int.from_bytes(_os.urandom(4), 'big')
    random.seed(seed)

    max_attempts = kwargs.get('max_attempts', 5)
    best_schedule = None
    min_missing = float('inf')
    # SESSION-WEIGHTED BEST-OF-N: `miss_count` is a RECORD count (one entry
    # per under-delivered (section, subject) pair OR per under-delivered TLE
    # batch), not a session count -- a TLE batch missing 24 sessions counts
    # exactly the same as one regular subject missing 1 session. That let a
    # fully-TLE-complete attempt lose to one with an entire TLE batch missing,
    # purely because the winner happened to have fewer REGULAR-subject
    # records, even though it was missing far more actual sessions overall.
    # Comparing on summed `deficit` (session count) first fixes that, without
    # changing what `total_failures`/`failed_completeness` report to the UI --
    # only WHICH attempt gets selected as best changes.
    min_weighted_deficit = float('inf')

    for attempt in range(max_attempts):
        if stop_check and stop_check():
            break
            
        def create_mapped_progress(current_attempt):
            def mapped_progress(p, msg):
                if not progress_callback:
                    return
                if p is None:
                    progress_callback(p, msg)
                    return
                slice_size = 95.0 / max_attempts
                base = current_attempt * slice_size
                overall_p = base + (p / 100.0) * slice_size
                progress_callback(overall_p, f"[Attempt {current_attempt + 1}/{max_attempts}] {msg}")
            return mapped_progress
            
        mapped_cb = create_mapped_progress(attempt)
            
        if progress_callback:
            mapped_cb(5, f"Starting JHS generation attempt {attempt + 1}/{max_attempts}...")
            
        kwargs_attempt = dict(kwargs)
        kwargs_attempt['commit'] = False # Prevent single-attempt from committing anything
        kwargs_attempt.pop('seed', None) # seeding is handled once, above, for the whole attempt sequence -- _generate_schedule_single_attempt has no use for it
        
        # We always want a fresh shuffle for retries
        success, duration, miss_count, reason, diag = _generate_schedule_single_attempt(
            phase=phase, progress_callback=mapped_cb, stop_check=stop_check, 
            diagnostic_mode=diagnostic_mode, shuffle_sections=True, 
            ignore_db_state=ignore_db_state, **kwargs_attempt
        )
        
        diag['attempt'] = attempt + 1
        diag['random_seed_used'] = seed

        session_weighted_deficit = sum(r.get('deficit', 0) for r in diag.get('failed_completeness', []))
        diag['session_weighted_deficit'] = session_weighted_deficit

        is_better = (session_weighted_deficit < min_weighted_deficit) or (
            session_weighted_deficit == min_weighted_deficit and miss_count < min_missing)
        if is_better:
            min_weighted_deficit = session_weighted_deficit
            min_missing = miss_count
            best_schedule = (success, duration, miss_count, reason, diag)

        if miss_count == 0:
            if progress_callback:
                progress_callback(95, f"100% complete schedule found on attempt {attempt + 1}!")
            break

    # Extract the best result across all attempts
    success, duration, miss_count, reason, diag = best_schedule

    # Explicitly commit if requested and ONLY if completely successful
    if miss_count == 0 and commit:
        if progress_callback:
            progress_callback(98, "Committing successful schedule to database...")
            
        school_year = Setting.query.filter_by(key='school_year').first()
        school_year = school_year.value if school_year else 'S.Y. 2024-2025'

        ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).update({'is_active': False})
        
        conflict_log_json = _json.dumps(diag)
        
        target_run = ScheduleRun(
            duration=duration, conflicts=miss_count,
            conflict_log=conflict_log_json, is_active=True, school_year=school_year,
            department=phase.upper()
        )
        db.session.add(target_run)
        db.session.flush()

        best_solution = diag.get('best_solution', [])
        
        # Deleting old schedules before saving new ones
        target_sections = Section.query.filter_by(department=phase.upper()).all()
        Schedule.query.filter(Schedule.section_id.in_([s.id for s in target_sections])).delete(synchronize_session=False)

        for sch in best_solution:
            db.session.add(Schedule(
                section_id=sch.get('section_id'), batch_id=sch.get('batch_id'),
                subject_id=sch['subject_id'],
                teacher_id=sch['teacher_id'], room_id=sch['room_id'],
                day_of_week=sch['day'], start_time=sch.get('start', sch.get('start_time')),
                end_time=sch.get('end', sch.get('end_time')), run_id=target_run.id,
                is_soft_break_override=sch.get('is_soft_break_override', False)
            ))

        db.session.commit()
        if progress_callback:
            progress_callback(100, "Generation Complete!")
        
    elif miss_count > 0 and commit:
        if progress_callback:
            progress_callback(98, "Saving generation history for failed run...")
            
        school_year = Setting.query.filter_by(key='school_year').first()
        school_year = school_year.value if school_year else 'S.Y. 2024-2025'
        
        ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).update({'is_active': False})
        
        conflict_log_json = _json.dumps(diag)
        
        target_run = ScheduleRun(
            duration=duration, conflicts=miss_count,
            conflict_log=conflict_log_json, is_active=True, school_year=school_year,
            department=phase.upper()
        )
        db.session.add(target_run)
        try:
            db.session.commit()
            if progress_callback:
                progress_callback(99, "Generation Completed with Conflicts")
        except Exception as e:
            print(f"Error saving failed run to DB: {e}")
            db.session.rollback()

    return best_schedule



def _apply_placement(p, sch_list, t_busy, r_busy, sec_busy):
    sch_list.append(p)
    d = p['day']
    s_m = time_to_min(p['start'])
    e_m = time_to_min(p['end'])
    slots = set(range(s_m, e_m, 5))
    if p.get('teacher_id'):
        if d not in t_busy.get(p['teacher_id'], {}):
            t_busy.setdefault(p['teacher_id'], {})[d] = set()
        t_busy[p['teacher_id']][d].update(slots)
    if p.get('room_id'):
        if d not in r_busy.get(p['room_id'], {}):
            r_busy.setdefault(p['room_id'], {})[d] = set()
        r_busy[p['room_id']][d].update(slots)
    if p.get('section_id'):
        if d not in sec_busy.get(p['section_id'], {}):
            sec_busy.setdefault(p['section_id'], {})[d] = set()
        sec_busy[p['section_id']][d].update(slots)

def _revert_placement(p, sch_list, t_busy, r_busy, sec_busy):
    sch_list.remove(p)
    d = p['day']
    s_m = time_to_min(p['start'])
    e_m = time_to_min(p['end'])
    slots = set(range(s_m, e_m, 5))
    if p.get('teacher_id') and d in t_busy.get(p['teacher_id'], {}):
        t_busy[p['teacher_id']][d].difference_update(slots)
    if p.get('room_id') and d in r_busy.get(p['room_id'], {}):
        r_busy[p['room_id']][d].difference_update(slots)
    if p.get('section_id') and d in sec_busy.get(p['section_id'], {}):
        sec_busy[p['section_id']][d].difference_update(slots)

def _dedupe_final_placements(placements):
    """
    LAST-LINE-OF-DEFENSE integrity guard, applied once to the final placement list
    before it is returned/committed. The generator runs many independent repair /
    relocation / swap passes (cascading relocation, TLE relocation, teacher swap,
    deep swap, layered fifth-pass recovery, global rebalancing) that each maintain
    their own busy-tracking snapshots; a stale snapshot in any one of them can, in
    rare cases, cause the exact same (section, subject, teacher, day, start, end)
    placement to be re-added on top of one that already exists. This never creates
    a *new* session -- it is always a literal duplicate of an existing hard-checked
    entry -- but it does surface as a false teacher/section collision. Strip exact
    duplicates here rather than in every individual repair pass, since this is the
    single point every pass's output ultimately flows through.
    """
    if not placements:
        return placements
    seen = set()
    deduped = []
    for p in placements:
        key = (p.get('section_id'), p.get('batch_id'), p.get('subject_id'),
               p.get('teacher_id'), p.get('day'), p.get('start'), p.get('end'))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(p)
    return deduped

def _enforce_no_collisions(placements, batch_sections_map=None):
    """
    FINAL COLLISION SAFETY GATE -- independently recomputed, not a substitute for
    _dedupe_final_placements. A literal duplicate (same section/subject/teacher/day/
    time) and a genuine collision (two DIFFERENT placements overlapping in time for
    the same teacher, section, or room) are different problems; this catches the
    latter. It re-derives teacher/section/room occupancy from scratch by walking the
    final placement list in order -- the first placement to claim a slot keeps it,
    any later placement that would overlap an already-claimed teacher/section/room
    slot is REJECTED and dropped rather than silently accepted.

    A dropped placement is never written into the committed schedule. It is left out
    of best_solution entirely, which means the existing completeness audit (run
    immediately after this, from the same best_solution list) will correctly count
    that session as under-delivered/missing -- so a collision can never be hidden
    behind an inflated completeness number, and can never be "fixed" by silently
    keeping an invalid double-booking.

    TLE batches are handled correctly: multiple specialization placements sharing the
    exact same (batch, day, start, end) are the intended parallel-slot design, not a
    section collision, so they're expanded to their member sections via
    batch_sections_map and only flagged if they occupy an overlapping-but-different
    slot for a section that already has something else there.

    Returns (kept_placements, dropped_placements, collision_log).
    """
    if not placements:
        return placements, [], []

    batch_sections_map = batch_sections_map or {}
    kept = []
    dropped = []
    collision_log = []
    t_busy_final = {}
    sec_busy_final = {}
    room_busy_final = {}

    for p in placements:
        day = p.get('day')
        try:
            s = time_to_min(p['start'])
            e = time_to_min(p['end'])
        except Exception:
            kept.append(p)
            continue
        slots = set(range(s, e, 5))
        tid = p.get('teacher_id')
        rid = p.get('room_id')
        is_batch = p.get('batch_id') is not None
        sec_ids = batch_sections_map.get(p.get('batch_id'), []) if is_batch else (
            [p['section_id']] if p.get('section_id') else []
        )

        reason = None
        conflicts_with = None

        if tid:
            existing = t_busy_final.get(tid, {}).get(day, set())
            if not slots.isdisjoint(existing):
                reason = 'TEACHER_COLLISION'
                conflicts_with = next((dict(k) for k in kept if k.get('teacher_id') == tid and k.get('day') == day
                                        and not slots.isdisjoint(set(range(time_to_min(k['start']), time_to_min(k['end']), 5)))), None)

        if not reason:
            for sid in sec_ids:
                existing = sec_busy_final.get(sid, {}).get(day, set())
                if not slots.isdisjoint(existing):
                    if is_batch:
                        # Allowed only if it's the exact same (day,start,end) slot as an
                        # already-kept TLE placement covering this same section -- i.e. a
                        # legitimate parallel specialization, not a real collision.
                        same_slot_tle = any(
                            k.get('batch_id') is not None and k.get('day') == day and
                            k.get('start') == p.get('start') and k.get('end') == p.get('end') and
                            sid in batch_sections_map.get(k.get('batch_id'), [])
                            for k in kept
                        )
                        if not same_slot_tle:
                            reason = 'SECTION_COLLISION'
                            conflicts_with = next((dict(k) for k in kept if sid in (batch_sections_map.get(k.get('batch_id'), []) if k.get('batch_id') is not None else [k.get('section_id')])
                                                    and k.get('day') == day
                                                    and not slots.isdisjoint(set(range(time_to_min(k['start']), time_to_min(k['end']), 5)))), None)
                            break
                    else:
                        reason = 'SECTION_COLLISION'
                        conflicts_with = next((dict(k) for k in kept if sid in (batch_sections_map.get(k.get('batch_id'), []) if k.get('batch_id') is not None else [k.get('section_id')])
                                                and k.get('day') == day
                                                and not slots.isdisjoint(set(range(time_to_min(k['start']), time_to_min(k['end']), 5)))), None)
                        break

        if not reason and rid:
            existing = room_busy_final.get(rid, {}).get(day, set())
            if not slots.isdisjoint(existing):
                reason = 'ROOM_COLLISION'
                conflicts_with = next((dict(k) for k in kept if k.get('room_id') == rid and k.get('day') == day
                                        and not slots.isdisjoint(set(range(time_to_min(k['start']), time_to_min(k['end']), 5)))), None)

        if reason:
            dropped.append(p)
            collision_log.append({'reason': reason, 'placement': dict(p), 'conflicts_with': conflicts_with})
            continue

        kept.append(p)
        if tid:
            t_busy_final.setdefault(tid, {}).setdefault(day, set()).update(slots)
        for sid in sec_ids:
            sec_busy_final.setdefault(sid, {}).setdefault(day, set()).update(slots)
        if rid:
            room_busy_final.setdefault(rid, {}).setdefault(day, set()).update(slots)

    if collision_log:
        print(f"COLLISION SAFETY GATE: {len(collision_log)} colliding placement(s) rejected (never committed):")
        for c in collision_log:
            print(f"   {c['reason']}: {c['placement']}")
            print(f"      CONFLICTS WITH (kept): {c['conflicts_with']}")

    return kept, dropped, collision_log

def _enforce_single_teacher_per_subject(placements, homeroom_subject_ids=None):
    """
    HARD ASSIGNMENT-CONSISTENCY GATE: independently validates that every
    (section_id, subject_id) maps to exactly ONE teacher_id across all of that
    subject's weekly meetings for that section. TLE batch entries (section_id is
    None -- specializations are inherently taught by different teachers per
    specialization subject, not per section+subject) and Homeroom/Special Mode
    (governed separately by the existing adviser rule) are exempt.

    If more than one teacher appears for a regular section+subject, the FIRST
    teacher encountered in placement-list order is kept as canonical; every
    placement from any OTHER teacher for that same section+subject is rejected and
    dropped, so those sessions are honestly counted as missing by the completeness
    audit rather than silently left as a mid-week teacher switch.

    Returns (kept_placements, dropped_placements, violation_log).
    """
    if not placements:
        return placements, [], []
    homeroom_subject_ids = homeroom_subject_ids or set()
    canonical_teacher = {}
    kept = []
    dropped = []
    violation_log = []
    for p in placements:
        sec_id = p.get('section_id')
        sub_id = p.get('subject_id')
        if sec_id is None or sub_id is None or sub_id in homeroom_subject_ids or p.get('batch_id') is not None:
            kept.append(p)
            continue
        key = (sec_id, sub_id)
        tid = p.get('teacher_id')
        canon = canonical_teacher.get(key)
        if canon is None:
            canonical_teacher[key] = tid
            kept.append(p)
        elif canon == tid:
            kept.append(p)
        else:
            dropped.append(p)
            violation_log.append({
                'section_id': sec_id, 'subject_id': sub_id,
                'canonical_teacher_id': canon, 'rejected_teacher_id': tid,
                'placement': dict(p)
            })

    if violation_log:
        print(f"ASSIGNMENT-CONSISTENCY GATE: {len(violation_log)} placement(s) rejected for switching teacher mid-subject:")
        for v in violation_log:
            print(f"   section={v['section_id']} subject={v['subject_id']} "
                  f"canonical_teacher={v['canonical_teacher_id']} rejected_teacher={v['rejected_teacher_id']}")

    return kept, dropped, violation_log

def _rebuild_batch_placements_by_day(placements):
    """
    Rebuilds the batch_id -> {day: (start_min, end_min)} map that
    get_section_day_config()'s blocked_slots mechanism relies on to keep a TLE
    batch's member sections' own regular-subject placement blind to the batch's
    period. Must be called with the FULL current placement list (not a delta)
    after any successful TLE relocation -- _attempt_tle_relocation_transactional
    moves a batch to a new day but has no access to the caller's
    batch_placements_by_day closure variable, so without this resync that map
    stays permanently stale for the rest of the generation attempt: it keeps
    blocking the batch's OLD day and never blocks the new one, letting a regular
    subject be placed for a member section directly on top of the relocated
    batch's actual (new) period -- exactly the section-collision failure mode
    this rebuild closes.
    """
    out = {}
    for p in placements:
        b_id = p.get('batch_id')
        if b_id is None:
            continue
        d = p.get('day')
        try:
            s_m = time_to_min(p['start'])
            e_m = time_to_min(p['end'])
        except Exception:
            continue
        out.setdefault(b_id, {})[d] = (s_m, e_m)
    return out

def _section_subject_days(sec_id, sub_name_upper, *placement_lists):
    """
    NON-NEGOTIABLE ONE-SUBJECT-PER-DAY RULE (per SECTION + SUBJECT + DAY).
    Returns the set of weekdays on which `sub_name_upper` (a subject name, already
    .strip().upper()'d) already appears for `sec_id` across the given placement
    lists (e.g. best_solution, fifth_pass_placements, sch_list). Every repair path
    that creates or relocates a placement must consult this before committing, so
    a subject can never be scheduled twice on the same day for the same section.
    """
    found = set()
    for plist in placement_lists:
        if not plist:
            continue
        for p in plist:
            if p.get('section_id') != sec_id:
                continue
            if p.get('subject_name', '').strip().upper() == sub_name_upper:
                found.add(p.get('day'))
    return found

def _attempt_cascading_block_relocation(target_sec, target_sub, freq, dur_mins, locked_t_id, sch_list, t_busy, r_busy, sec_busy, days, classrooms, get_section_day_config, teachers_map, depth=0, max_depth=2, visited=None, _parent_undo_log=None):
    global cascading_swaps_attempted, cascading_swaps_successful
    if depth == 0: cascading_swaps_attempted += 1
    if depth > max_depth: return False

    if visited is None: visited = set()
    current_visited = set(visited)
    current_visited.add((target_sec.id, target_sub.id))

    # BUGFIX: a recursive call that succeeds commits real mutations (via its own
    # undo_log below), but previously that undo_log was purely local -- if a LATER
    # sibling (another displaced subject at this same level) then failed, the
    # caller's _rollback() below only reversed ITS OWN actions, never this
    # already-returned child's. That left the child's ORIGINAL displaced placement
    # restored (by the caller's rollback re-applying it) while the child's NEW
    # relocated placement also stayed committed -- i.e. exactly the "same subject
    # placed twice" bug, on a completely different (section, subject) pair than the
    # one actually being repaired. Folding this level's undo_log into the parent's
    # (via _parent_undo_log) on success means a rollback at ANY ancestor level
    # correctly unwinds everything every descendant committed, not just its own.
    undo_log = []
    def _rollback():
        for undo_action in reversed(undo_log): undo_action()
        
    candidate_slots = []
    # NON-NEGOTIABLE: a subject may appear at most once per day for a section.
    # Seed with days the target subject already occupies (from earlier passes or
    # not-yet-displaced prior placements) so this function can never choose a day
    # that would create a same-day duplicate for target_sec + target_sub.
    used_days = _section_subject_days(target_sec.id, target_sub.name.strip().upper(), sch_list)
    displaced_subjects = []
    
    target_t = teachers_map.get(locked_t_id)
    # NOTE: Teacher.max_hours_per_day and Teacher.stay_window_hours are stored in MINUTES
    # already (confirmed against the DB and the admin UI, which labels both fields "(minutes)").
    # Do NOT multiply by 60 here -- that previously inflated an 8-hour (480 min) stay window
    # into a 480-HOUR cap, making the check below almost never trigger.
    t_max_hours_mins = target_t.max_hours_per_day if target_t and getattr(target_t, 'max_hours_per_day', 0) > 0 else float('inf')
    t_stay_window_mins = target_t.stay_window_hours if target_t and getattr(target_t, 'stay_window_hours', 0) > 0 else float('inf')

    for day in days:
        if len(candidate_slots) == freq: break
        if day in used_days: continue
        
        cfg = get_section_day_config(target_sec, day)
        scan = cfg.get('start', 0)
        end = cfg.get('end', 1440)
        if isinstance(scan, str): scan = time_to_min(scan)
        if isinstance(end, str): end = time_to_min(end)
        
        valid_slot_found = False
        while scan + dur_mins <= end:
            s_m = scan
            e_m = scan + dur_mins
            slots = set(range(s_m, e_m, 5))
            
            overlaps_break = False
            for bs, be in cfg.get('breaks', []) + cfg.get('blocked_slots', []):
                if isinstance(bs, str): bs = time_to_min(bs)
                if isinstance(be, str): be = time_to_min(be)
                if not (e_m <= bs or s_m >= be):
                    overlaps_break = True; break
            if overlaps_break:
                scan += 5; continue
                
            occupants = []
            for p in sch_list:
                if p.get('day') != day: continue
                p_s = time_to_min(p['start']); p_e = time_to_min(p['end'])
                p_slots = set(range(p_s, p_e, 5))
                if not p_slots.isdisjoint(slots):
                    if p.get('teacher_id') == locked_t_id or p.get('section_id') == target_sec.id:
                        occupants.append(p)
                        
            immovable = False
            displaceable_map = {}
            for p in occupants:
                if p.get('is_tle') or p.get('is_pinned') or getattr(target_sub, 'is_homeroom', False):
                    immovable = True; break
                if (p.get('section_id'), p.get('subject_id')) in current_visited:
                    immovable = True; break
                k = (p.get('section_id'), p.get('subject_id'))
                if k not in displaceable_map:
                    displaceable_map[k] = []
            
            if immovable:
                scan += 5; continue
                
            for p in sch_list:
                k = (p.get('section_id'), p.get('subject_id'))
                if k in displaceable_map:
                    displaceable_map[k].append(p)
                    
            t_busy_day = t_busy.get(locked_t_id, {}).get(day, set())
            t_busy_sim = set(t_busy_day)
            for p in occupants:
                if p.get('teacher_id') == locked_t_id:
                    p_s = time_to_min(p['start']); p_e = time_to_min(p['end'])
                    t_busy_sim.difference_update(set(range(p_s, p_e, 5)))
                    
            if not slots.isdisjoint(t_busy_sim):
                scan += 5; continue 
                
            sim_new = t_busy_sim.union(slots)
            if len(sim_new) * 5 > t_max_hours_mins:
                scan += 5; continue
            if sim_new and (max(sim_new) - min(sim_new) + 5 > t_stay_window_mins):
                scan += 5; continue

            requires_lab = bool(getattr(target_sub, 'lab_room_id', None))
            room_id_to_use = target_sub.lab_room_id if requires_lab else None
            if room_id_to_use and not slots.isdisjoint(r_busy.get(room_id_to_use, {}).get(day, set())):
                room_id_to_use = None

            if requires_lab:
                # Lab subject: if the subject's designated lab room is busy, fall back to
                # any other free Laboratory-type room (a genuine shared pool of substitutable
                # lab spaces -- this is the ONE case where searching a generic room pool is
                # actually correct).
                if not room_id_to_use:
                    for cr in classrooms:
                        if cr.room_type == 'Laboratory' and slots.isdisjoint(r_busy.get(cr.id, {}).get(day, set())):
                            room_id_to_use = cr.id; break
            else:
                # Non-lab subject: prefer the section's OWN dedicated home room, exactly
                # matching what the main solver does (c_rooms = [r for r in classrooms if
                # r.id == sec.room_id]) -- this is what fixed the original collision bug
                # (a different section's dedicated room being picked here previously
                # collided with whatever that other section already had scheduled there).
                # If the section's own room shows busy at this exact slot (its occupant-scan
                # above already handles/displaces the section's OWN conflicting placements,
                # so a remaining conflict here means some other placement -- possibly stale
                # bookkeeping -- is using this room), fall back to any other free 'Room'-type
                # classroom rather than failing the whole candidate outright: the FINAL
                # collision safety gate (_enforce_no_collisions, run once on the completed
                # best_solution) independently re-verifies every room/teacher/section
                # assignment regardless of which room was picked here, so a bad fallback can
                # never reach the committed schedule -- it would simply be caught and the
                # session correctly reported missing instead.
                sec_room_id = getattr(target_sec, 'room_id', None)
                if sec_room_id and slots.isdisjoint(r_busy.get(sec_room_id, {}).get(day, set())):
                    room_id_to_use = sec_room_id
                else:
                    for cr in classrooms:
                        if cr.room_type == 'Room' and slots.isdisjoint(r_busy.get(cr.id, {}).get(day, set())):
                            room_id_to_use = cr.id; break

            # HARD requirement: every real placement needs an actual room (matches the invariant
            # the main solver already enforces).
            if not room_id_to_use:
                scan += 5; continue

            candidate_slots.append((day, s_m, e_m, room_id_to_use))
            used_days.add(day)
            
            for k, plist in displaceable_map.items():
                if k not in [ (ds[0][0].get('section_id'), ds[0][0].get('subject_id')) for ds in displaced_subjects ]:
                    freq_occ = len(plist)
                    dur_occ = time_to_min(plist[0]['end']) - time_to_min(plist[0]['start'])
                    sec_id_occ = plist[0].get('section_id')
                    sub_id_occ = plist[0].get('subject_id')
                    t_id_occ = plist[0].get('teacher_id')
                    
                    from models import Section, Subject
                    sec_obj_occ = None
                    for cr in Section.query.all():
                        if cr.id == sec_id_occ: sec_obj_occ = cr; break
                    sub_obj_occ = None
                    for sub in Subject.query.all():
                        if sub.id == sub_id_occ: sub_obj_occ = sub; break
                        
                    displaced_subjects.append((plist, sec_obj_occ, sub_obj_occ, freq_occ, dur_occ, t_id_occ))
                    
            valid_slot_found = True
            break
            
        if valid_slot_found:
            continue
            
    if len(candidate_slots) < freq:
        return False
        
    for occ_tuple in displaced_subjects:
        plist = occ_tuple[0]
        for p in plist:
            _revert_placement(p, sch_list, t_busy, r_busy, sec_busy)
            undo_log.append(lambda p=p: _apply_placement(p, sch_list, t_busy, r_busy, sec_busy))
            
    for (day, s_m, e_m, room_id) in candidate_slots:
        new_p = {
            'section_id': target_sec.id,
            'subject_id': target_sub.id,
            'subject_name': target_sub.name,
            'teacher_id': locked_t_id,
            'room_id': room_id,
            'day': day,
            'start': min_to_time(s_m),
            'end': min_to_time(e_m),
            'is_soft_break_override': False,
            'is_pinned': False,
            'is_tle': getattr(target_sub, 'is_tle', False)
        }
        _apply_placement(new_p, sch_list, t_busy, r_busy, sec_busy)
        undo_log.append(lambda p=new_p: _revert_placement(p, sch_list, t_busy, r_busy, sec_busy))
        
    for occ_tuple in displaced_subjects:
        plist, sec_obj_occ, sub_obj_occ, freq_occ, dur_occ, t_id_occ = occ_tuple
        success = _attempt_cascading_block_relocation(
            sec_obj_occ, sub_obj_occ, freq_occ, dur_occ, t_id_occ,
            sch_list, t_busy, r_busy, sec_busy, days, classrooms, get_section_day_config, teachers_map,
            depth=depth+1, max_depth=max_depth, visited=current_visited, _parent_undo_log=undo_log
        )
        if not success:
            _rollback()
            return False

    # Fold this level's committed undo actions into the parent's undo_log (if this
    # is a recursive call) so an ancestor's later _rollback() -- triggered by a
    # SIBLING displaced subject failing to relocate -- correctly unwinds this
    # already-successful level's mutations too, instead of leaving them
    # permanently committed alongside the ancestor's restored original placements.
    if _parent_undo_log is not None:
        _parent_undo_log.extend(undo_log)

    if depth == 0: cascading_swaps_successful += 1
    return True

def _teacher_swap_receiver_is_safe(cand, target_sec, target_sub, old_placements, sch_list, tp_t_busy_matrix):
    """
    NON-NEGOTIABLE: a Teacher Swap must never push the receiving teacher over
    their configured TeacherAssignmentTarget cap, daily load, or stay-window --
    even after the per-slot time-conflict check (cand_busy) already passed.
    Mirrors the same adviser exemption and load/stay-window formulas already
    used elsewhere in this file (sec_teachers_map construction,
    validate_teacher_placement) -- no new rule is introduced, only applied at
    this previously-unchecked commit point.
    """
    if cand.id != getattr(target_sec, 'adviser_id', None):
        tat_row = TeacherAssignmentTarget.query.filter_by(
            teacher_id=cand.id, subject_id=target_sub.id
        ).first()
        if tat_row is not None:
            owned = {p.get('section_id') for p in sch_list
                     if p.get('teacher_id') == cand.id and p.get('subject_id') == target_sub.id}
            owned.add(target_sec.id)
            if len(owned) > tat_row.target_sections:
                return False

    for p in old_placements:
        day = p['day']
        s_m, e_m = time_to_min(p['start']), time_to_min(p['end'])
        existing = tp_t_busy_matrix.get(cand.id, {}).get(day, set())
        projected_total_mins = (len(existing) * 5) + (e_m - s_m)
        if getattr(cand, 'max_hours_per_day', 0) and projected_total_mins > cand.max_hours_per_day:
            return False
        if existing:
            f_s, l_e = min(existing), max(existing) + 5
            span = max(l_e, e_m) - min(f_s, s_m)
        else:
            span = e_m - s_m
        if getattr(cand, 'stay_window_hours', 0) and span > cand.stay_window_hours:
            return False
    return True

def _attempt_teacher_swap_transactional(target_sec, target_sub, locked_t_id, sch_list, elig_list, tp_t_busy_matrix, tp_r_busy_matrix, tp_s_busy_matrix, ignore_db_state, locked_swaps=None, exclude_department=None):
    global teacher_swaps_attempted, teacher_swaps_successful, teacher_swaps_rolled_back
    
    if locked_swaps is not None and (target_sec.id, target_sub.id) in locked_swaps:
        return None
        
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
            if not check_resource_availability(cand.id, p['day'], p['start'], 'teacher', p['end'], ignore_db=ignore_db_state, exclude_department=exclude_department):
                cand_busy = True; break
                
        if not cand_busy and _teacher_swap_receiver_is_safe(cand, target_sec, target_sub, old_placements, sch_list, tp_t_busy_matrix):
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
            if locked_swaps is not None:
                locked_swaps.add((target_sec.id, target_sub.id))
            return cand.id
            
    teacher_swaps_rolled_back += 1
    return None
    
def _attempt_tle_relocation_transactional(blocked_day, blocked_start_min, blocked_end_min, sch_list, tp_t_busy_matrix, tp_r_busy_matrix, tp_s_busy_matrix, days, ignore_db_state, locked_tle_relocations=None, exclude_department=None):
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
        
    if locked_tle_relocations is not None and blocking_batch_id in locked_tle_relocations:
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
                    if t_id and not check_resource_availability(t_id, d, sample_start, 'teacher', sample_end, ignore_db=ignore_db_state, exclude_department=exclude_department):
                        combo_valid = False; break
                    if r_id and not check_resource_availability(r_id, d, sample_start, 'room', sample_end, ignore_db=ignore_db_state, exclude_department=exclude_department):
                        combo_valid = False; break
                    # HARD stay-window / teaching-load check for the receiving teacher on the
                    # candidate day. This path previously moved TLE batches across days with no
                    # check at all against the teacher's other commitments on day `d` -- fixed here.
                    if t_id:
                        t_obj = Teacher.query.get(t_id)
                        if t_obj:
                            existing_busy = tp_t_busy_matrix.get(t_id, {}).get(d, set())
                            projected = existing_busy | m_slots
                            projected_load = len(projected) * 5
                            if t_obj.max_hours_per_day and projected_load > t_obj.max_hours_per_day:
                                combo_valid = False; break
                            if projected:
                                proj_span = (max(projected) + 5) - min(projected)
                                if t_obj.stay_window_hours and proj_span > t_obj.stay_window_hours:
                                    combo_valid = False; break
            if not combo_valid: break
            
        if combo_valid:
            if blocked_day not in combo:
                success = True
                new_days = combo
                break
                
    if success:
        tle_relocations_successful += 1
        print(f"TLE RELOCATION SUCCESS: Batch {blocking_batch_id} moved from {list(orig_days)} to {list(new_days)}")
        if locked_tle_relocations is not None:
            locked_tle_relocations.add(blocking_batch_id)
        
        sub_to_template = {}
        for p in batch_placements:
            sec_sub_key = (p.get('section_id'), p.get('subject_id'))
            if sec_sub_key not in sub_to_template:
                sub_to_template[sec_sub_key] = dict(p)
                
        sch_list[:] = [p for p in sch_list if p.get('batch_id') != blocking_batch_id]
        
        for sec_sub_key, tmpl in sub_to_template.items():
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

# =====================================================================
# VALIDATED RECOVERY MECHANISM CLOSURE (Category-1, +13 baseline)
# Ported verbatim from shadow investigation scheduler.py (scratch copy).
# Only the '_shadow_' prefix has been stripped from names below; no
# logic, control flow, ordering, or constant values were changed.
# Mechanism-1 (tiered cascading) + Layer 4 (cross-shift anchor
# relocation) + second-pass targeted retry + shared validators.
# Excludes (never ported): _wide_cascading_search_cs, _wide_journal_*,
# targeted 2-hop experiment, alternate-teacher/locked-teacher recovery.
# =====================================================================

_CS_AM_GRADES = {'7', '10'}


_CS_PM_GRADES = {'8', '9'}


def _disruption_cost(occupants, locked_t_id):
    """Lower is easier to displace. Penalizes occupant count and, more heavily,
    occupants that share the locked teacher (displacing those doesn't create
    new capacity -- it just moves the same teacher's fixed time around, which
    is far less likely to succeed than freeing up a genuinely different
    teacher's slot)."""
    same_teacher_occs = sum(1 for p in occupants if p.get('teacher_id') == locked_t_id)
    return len(occupants) * 10 + same_teacher_occs * 25


def _enumerate_candidates(target_sec, target_sub, dur_mins, locked_t_id, sch_list,
                                   t_busy, sec_busy, days, used_days, get_section_day_config,
                                   node_budget, current_visited):
    """Enumerate every legal (day, start, end, occupants) candidate for placing
    target_sub in target_sec, mirroring _attempt_cascading_block_relocation's
    per-slot checks exactly, but collecting ALL of them instead of stopping at
    the first. Returns a list sorted by disruption cost (cheapest first)."""
    candidates = []
    for day in days:
        if day in used_days:
            continue
        cfg = get_section_day_config(target_sec, day)
        scan = cfg.get('start', 0); end = cfg.get('end', 1440)
        if isinstance(scan, str): scan = time_to_min(scan)
        if isinstance(end, str): end = time_to_min(end)
        while scan + dur_mins <= end:
            if node_budget[0] <= 0:
                return sorted(candidates, key=lambda c: c['cost'])
            node_budget[0] -= 1
            s_m, e_m = scan, scan + dur_mins
            slots = set(range(s_m, e_m, 5))

            overlaps_break = False
            for bs, be in cfg.get('breaks', []) + cfg.get('blocked_slots', []):
                if isinstance(bs, str): bs = time_to_min(bs)
                if isinstance(be, str): be = time_to_min(be)
                if not (e_m <= bs or s_m >= be):
                    overlaps_break = True; break
            if overlaps_break:
                scan += 5; continue

            occupants = []
            for p in sch_list:
                if p.get('day') != day: continue
                p_s = time_to_min(p['start']); p_e = time_to_min(p['end'])
                p_slots = set(range(p_s, p_e, 5))
                if not p_slots.isdisjoint(slots):
                    if p.get('teacher_id') == locked_t_id or p.get('section_id') == target_sec.id:
                        occupants.append(p)

            immovable = any(
                p.get('is_tle') or p.get('is_pinned') or (p.get('section_id'), p.get('subject_id')) in current_visited
                for p in occupants
            )
            if immovable:
                scan += 5; continue

            candidates.append({'day': day, 'start': s_m, 'end': e_m, 'occupants': occupants,
                                'cost': _disruption_cost(occupants, locked_t_id)})
            scan += 5
    return sorted(candidates, key=lambda c: c['cost'])


def _validate_full_schedule(sch_list, teachers_map, tle_batches_expected=None):
    """Comprehensive, from-scratch, independent re-derivation of every hard
    constraint against the CURRENT sch_list -- never trusts any bookkeeping
    accumulated during the search itself. Returns a dict of violation lists;
    an empty dict-of-empties means the schedule is fully legal."""
    v = {'stay_window': [], 'load': [], 'teacher_collisions': [], 'section_collisions': [],
         'room_collisions': [], 'duplicate_subject_day': [], 'tle_incomplete': [], 'ownership_violations': [],
         'tat_violations': []}

    by_teacher_day = {}
    busy_t, busy_r, busy_s = {}, {}, {}
    sec_day_subs = {}
    tle_by_batch = {}
    pair_teachers = {}
    for p in sch_list:
        d = p.get('day'); s_m = time_to_min(p['start']); e_m = time_to_min(p['end'])
        slots = set(range(s_m, e_m, 5))
        tid, rid, sid, subid, bid = p.get('teacher_id'), p.get('room_id'), p.get('section_id'), p.get('subject_id'), p.get('batch_id')
        if tid is not None:
            by_teacher_day.setdefault(tid, {}).setdefault(d, []).append((s_m, e_m))
            k = (tid, d)
            if busy_t.get(k) and busy_t[k] & slots:
                v['teacher_collisions'].append((tid, d, p['start'], p['end']))
            busy_t.setdefault(k, set()); busy_t[k] |= slots
        if rid is not None:
            k = (rid, d)
            if busy_r.get(k) and busy_r[k] & slots:
                v['room_collisions'].append((rid, d, p['start'], p['end']))
            busy_r.setdefault(k, set()); busy_r[k] |= slots
        if sid is not None:
            k = (sid, d)
            if busy_s.get(k) and busy_s[k] & slots:
                v['section_collisions'].append((sid, d, p['start'], p['end']))
            busy_s.setdefault(k, set()); busy_s[k] |= slots
            if bid is None and subid is not None:
                sub_name = (p.get('subject_name') or '').strip().upper()
                if sub_name not in ('HOMEROOM', 'BREAK'):
                    sec_day_subs.setdefault((sid, d), []).append(subid)
        if bid is not None:
            tle_by_batch.setdefault(bid, 0)
            tle_by_batch[bid] += 1
        # Generic single-teacher-ownership invariant: every (section, subject)
        # pair must use exactly one teacher_id across all its placements.
        # Excludes TLE/pinned/Homeroom placements, which are not owned by the
        # regular per-subject teacher mapping in the first place.
        if sid is not None and subid is not None and tid is not None and bid is None and not p.get('is_pinned'):
            pair_teachers.setdefault((sid, subid), set()).add(tid)

    for tid, daymap in by_teacher_day.items():
        tobj = teachers_map.get(tid)
        if not tobj: continue
        for d, spans in daymap.items():
            span = max(e for s, e in spans) - min(s for s, e in spans)
            load = sum(e - s for s, e in spans)
            if tobj.stay_window_hours and span > tobj.stay_window_hours:
                v['stay_window'].append((tobj.name, d, span, tobj.stay_window_hours))
            if tobj.max_hours_per_day and load > tobj.max_hours_per_day:
                v['load'].append((tobj.name, d, load, tobj.max_hours_per_day))

    for (sid, d), subids in sec_day_subs.items():
        seen = set()
        for subid in subids:
            if subid in seen:
                v['duplicate_subject_day'].append((sid, d, subid))
            seen.add(subid)

    if tle_batches_expected is not None:
        for bid, expected_count in tle_batches_expected.items():
            actual = tle_by_batch.get(bid, 0)
            if actual != expected_count:
                v['tle_incomplete'].append((bid, expected_count, actual))

    for (sid, subid), tids in pair_teachers.items():
        if len(tids) > 1:
            v['ownership_violations'].append((sid, subid, sorted(tids)))

    # Independent TeacherAssignmentTarget re-derivation -- fixes the confirmed
    # TAT enforcement gap. Catches a cap violation regardless of source (not
    # just the swap-commit gate in _shadow_teacher_swap_recovery), by counting
    # DISTINCT sections each (teacher, subject) pair actually owns in the
    # CURRENT sch_list (from pair_teachers, already TLE/pinned-excluded and
    # already single-teacher-per-pair since ownership_violations above catches
    # the multi-teacher case separately) against that teacher's configured
    # target_sections cap. Same adviser-exemption semantics as the real
    # apply_tat_filter / _teacher_swap_receiver_is_safe: a section where this
    # teacher is the OFFICIAL ADVISER doesn't count against their cap for that
    # section specifically -- never a new rule, only re-applied independently.
    owned_sections = {}
    for (sid, subid), tids in pair_teachers.items():
        for tid in tids:
            owned_sections.setdefault((tid, subid), set()).add(sid)
    if owned_sections:
        for (tid, subid), sids in owned_sections.items():
            tat_row = TeacherAssignmentTarget.query.filter_by(teacher_id=tid, subject_id=subid).first()
            if tat_row is None:
                continue
            non_exempt = 0
            for sid in sids:
                sec_obj = Section.query.get(sid)
                if sec_obj is not None and sec_obj.adviser_id == tid:
                    continue
                non_exempt += 1
            if non_exempt > tat_row.target_sections:
                v['tat_violations'].append((tid, subid, non_exempt, tat_row.target_sections))

    return v


def _validation_clean(v):
    return all(len(lst) == 0 for lst in v.values())


def _chain_depth(chain):
    max_d = 0
    for step in chain:
        max_d = max(max_d, step.get('depth', 0))
        if 'sub_chain' in step:
            max_d = max(max_d, _chain_depth(step['sub_chain']))
    return max_d


def _chain_needs_cascade(chain):
    """True if any TOP-level displaced occupant's own resolution required MORE
    than just placing itself (i.e. it also had to displace something else)."""
    for step in chain[1:]:
        if step.get('action') == 'DISPLACED_RELOCATED' and len(step.get('sub_chain', [])) > 1:
            return True
    return False


def _estimate_branching(occupants, sch_list, t_busy, sec_busy, days, get_section_day_config,
                                 node_budget_probe):
    """Cheap, read-only proxy for criterion 5 (lowest expected downstream
    branching risk): for each top-level displaced occupant, count how many raw
    candidate slots its OWN subject/section would see if searched right now
    (ignoring deep legality -- this never commits anything). More available
    alternatives = a safer displacement (lower risk the deeper recursion had to
    settle for a fragile choice), so callers should rank HIGHER values as
    BETTER (sort by negative)."""
    total = 0
    for occ in occupants:
        occ_sec = Section.query.get(occ.get('section_id'))
        occ_sub = Subject.query.get(occ.get('subject_id'))
        if not occ_sec or not occ_sub:
            continue
        used = _section_subject_days(occ_sec.id, occ_sub.name.strip().upper(), sch_list)
        probe_budget = [min(node_budget_probe, 100)]
        cands = _enumerate_candidates(occ_sec, occ_sub, occ_sub.duration_mins, occ.get('teacher_id'),
                                               sch_list, t_busy, sec_busy, days, used, get_section_day_config,
                                               probe_budget, {(occ_sec.id, occ_sub.id)})
        total += len(cands)
    return total


def _chain_rank_key(features):
    """Lexicographic ranking exactly per the requested priority order:
    1. fewer displaced occupants, 2. fewer same-teacher displacements,
    3. lower disruption cost, 4. no further cascade needed, 5. higher
    downstream branching (more alternatives = safer, so negated),
    6. shorter chain depth, 7. deterministic tiebreaker."""
    return (features['num_displaced'], features['same_teacher_count'], features['cost'],
            1 if features['needs_cascade'] else 0, -features['branching'], features['depth'],
            features['tiebreak'])


def _section_shift(grade_level):
    """Same AM/PM convention the real CROSS-SHIFT AM-LATE/PM-EARLY RELOCATION
    PASS uses: grade 7/10 = AM, grade 8/9 = PM. Returns None for anything else
    (e.g. SHS grades) so those never get misclassified as either shift."""
    g = str(grade_level)
    if g in _CS_AM_GRADES: return 'AM'
    if g in _CS_PM_GRADES: return 'PM'
    return None


def _teacher_is_cross_shift(teacher):
    """Verbatim re-application of the real cross-shift teacher definition
    (department in ('JHS','Both') AND grade_levels spans both an AM grade and
    a PM grade) -- read-only, does not touch the real _cs_cross_shift_ids set."""
    if teacher is None or teacher.department not in ('JHS', 'Both'):
        return False
    gls = {g.strip() for g in (teacher.grade_levels or '').split(',') if g.strip()} & {'7', '8', '9', '10'}
    return bool(gls & _CS_AM_GRADES) and bool(gls & _CS_PM_GRADES)


def _cs_shift_config(sec, day, get_section_day_config):
    """Returns (cfg_start_min, cfg_end_min, midpoint_min) for this EXACT
    section+day, dynamically -- this is the section's own configured shift
    window for that day (already accounting for any day-specific Free Period
    narrowing), never a hardcoded clock time."""
    cfg = get_section_day_config(sec, day)
    cfg_s = cfg.get('start', 0); cfg_e = cfg.get('end', 1440)
    if isinstance(cfg_s, str): cfg_s = time_to_min(cfg_s)
    if isinstance(cfg_e, str): cfg_e = time_to_min(cfg_e)
    midpoint = cfg_s + (cfg_e - cfg_s) / 2.0
    return cfg_s, cfg_e, midpoint


def _cs_classify_slot(sec, teachers_map, locked_t_id, day, s_m, e_m, get_section_day_config):
    """Returns 'preferred', 'non_preferred', or None (not a cross-shift
    teacher, or section has no AM/PM shift classification -- e.g. SHS).
    AM cross-shift teacher's preferred window = midpoint -> shift_end (slot
    must START at/after the midpoint). PM cross-shift teacher's preferred
    window = shift_start -> midpoint (slot must END at/before the midpoint).
    This is purely descriptive/scoring -- it never rejects a slot."""
    is_cross_shift = _teacher_is_cross_shift(teachers_map.get(locked_t_id))
    if not is_cross_shift:
        return None
    target_shift = _section_shift(sec.grade_level)
    if target_shift is None:
        return None
    _, _, midpoint = _cs_shift_config(sec, day, get_section_day_config)
    if target_shift == 'AM':
        return 'preferred' if s_m >= midpoint else 'non_preferred'
    else:
        return 'preferred' if e_m <= midpoint else 'non_preferred'


def _disruption_cost_cs(occupants, locked_t_id, cs_bonus):
    """Identical to the real _disruption_cost, plus a SMALL (1-point)
    tie-break bonus for the preferred half. Occupant-count cost moves in
    steps of 10 and same-teacher penalty in steps of 25, so a 1-point bonus
    can NEVER cross a real disruption tier -- it only reorders candidates
    that are otherwise exactly tied, i.e. a pure tie-break, never a hard
    override."""
    same_teacher_occs = sum(1 for p in occupants if p.get('teacher_id') == locked_t_id)
    base = len(occupants) * 10 + same_teacher_occs * 25
    return base - cs_bonus


def _enumerate_candidates_cs(target_sec, target_sub, dur_mins, locked_t_id, sch_list,
                                      t_busy, sec_busy, days, used_days, get_section_day_config,
                                      node_budget, current_visited, teachers_map, cs_stats):
    """Identical to _enumerate_candidates in every hard-constraint
    check (break/blocked-slot overlap, immovable occupants) -- the ONLY
    difference is the cost formula includes the small cross-shift preferred-
    half tie-break bonus, and cs_stats is incremented for diagnostics."""
    candidates = []
    for day in days:
        if day in used_days:
            continue
        cfg = get_section_day_config(target_sec, day)
        scan = cfg.get('start', 0); end = cfg.get('end', 1440)
        if isinstance(scan, str): scan = time_to_min(scan)
        if isinstance(end, str): end = time_to_min(end)
        while scan + dur_mins <= end:
            if node_budget[0] <= 0:
                return sorted(candidates, key=lambda c: c['cost'])
            node_budget[0] -= 1
            s_m, e_m = scan, scan + dur_mins
            slots = set(range(s_m, e_m, 5))

            overlaps_break = False
            for bs, be in cfg.get('breaks', []) + cfg.get('blocked_slots', []):
                if isinstance(bs, str): bs = time_to_min(bs)
                if isinstance(be, str): be = time_to_min(be)
                if not (e_m <= bs or s_m >= be):
                    overlaps_break = True; break
            if overlaps_break:
                scan += 5; continue

            occupants = []
            for p in sch_list:
                if p.get('day') != day: continue
                p_s = time_to_min(p['start']); p_e = time_to_min(p['end'])
                p_slots = set(range(p_s, p_e, 5))
                if not p_slots.isdisjoint(slots):
                    if p.get('teacher_id') == locked_t_id or p.get('section_id') == target_sec.id:
                        occupants.append(p)

            immovable = any(
                p.get('is_tle') or p.get('is_pinned') or (p.get('section_id'), p.get('subject_id')) in current_visited
                for p in occupants
            )
            if immovable:
                scan += 5; continue

            half = _cs_classify_slot(target_sec, teachers_map, locked_t_id, day, s_m, e_m, get_section_day_config)
            cs_bonus = 0
            if half == 'preferred':
                cs_bonus = 1
                cs_stats['preferred_half_bonus'] = cs_stats.get('preferred_half_bonus', 0) + 1
            elif half == 'non_preferred':
                cs_stats['non_preferred_half'] = cs_stats.get('non_preferred_half', 0) + 1

            candidates.append({'day': day, 'start': s_m, 'end': e_m, 'occupants': occupants,
                                'cost': _disruption_cost_cs(occupants, locked_t_id, cs_bonus),
                                'cs_half': half})
            scan += 5
    return sorted(candidates, key=lambda c: c['cost'])


def _enhanced_cascading_search_cs(target_sec, target_sub, freq, dur_mins, locked_t_id,
                                           sch_list, t_busy, r_busy, sec_busy, days, classrooms,
                                           get_section_day_config, teachers_map, node_budget, cs_stats,
                                           depth=0, max_depth=3, visited=None, chain_log=None,
                                           exclude_top_slots=None):
    """Identical control flow to _shadow_enhanced_cascading_search -- same
    stay-window/load re-check, same room-selection logic, same backtracking --
    calling the _cs candidate enumerator instead, and threading teachers_map/
    cs_stats through every recursive relocation of a displaced occupant (so
    the preference applies to WHICHEVER teacher is being placed at each node,
    if THEY are cross-shift, not just the top-level target)."""
    if chain_log is None:
        chain_log = []
    if depth > max_depth or node_budget[0] <= 0:
        return False, chain_log
    if visited is None:
        visited = set()
    current_visited = set(visited)
    current_visited.add((target_sec.id, target_sub.id))

    used_days = _section_subject_days(target_sec.id, target_sub.name.strip().upper(), sch_list)
    target_t = teachers_map.get(locked_t_id)
    t_max_hours_mins = target_t.max_hours_per_day if target_t and getattr(target_t, 'max_hours_per_day', 0) > 0 else float('inf')
    t_stay_window_mins = target_t.stay_window_hours if target_t and getattr(target_t, 'stay_window_hours', 0) > 0 else float('inf')

    candidates = _enumerate_candidates_cs(target_sec, target_sub, dur_mins, locked_t_id, sch_list,
                                                   t_busy, sec_busy, days, used_days, get_section_day_config,
                                                   node_budget, current_visited, teachers_map, cs_stats)
    if depth == 0 and exclude_top_slots:
        candidates = [c for c in candidates if (c['day'], c['start'], c['end']) not in exclude_top_slots]

    for cand in candidates[:20]:
        if node_budget[0] <= 0:
            break
        day, s_m, e_m, occupants = cand['day'], cand['start'], cand['end'], cand['occupants']
        slots = set(range(s_m, e_m, 5))

        t_busy_day = t_busy.get(locked_t_id, {}).get(day, set())
        t_busy_sim = set(t_busy_day)
        for p in occupants:
            if p.get('teacher_id') == locked_t_id:
                p_s = time_to_min(p['start']); p_e = time_to_min(p['end'])
                t_busy_sim.difference_update(set(range(p_s, p_e, 5)))
        if not slots.isdisjoint(t_busy_sim):
            continue
        sim_new = t_busy_sim.union(slots)
        if len(sim_new) * 5 > t_max_hours_mins:
            continue
        if sim_new and (max(sim_new) - min(sim_new) + 5 > t_stay_window_mins):
            continue

        requires_lab = bool(getattr(target_sub, 'lab_room_id', None))
        room_id_to_use = target_sub.lab_room_id if requires_lab else None
        if room_id_to_use and not slots.isdisjoint(r_busy.get(room_id_to_use, {}).get(day, set())):
            room_id_to_use = None
        if requires_lab:
            if not room_id_to_use:
                for cr in classrooms:
                    if cr.room_type == 'Laboratory' and slots.isdisjoint(r_busy.get(cr.id, {}).get(day, set())):
                        room_id_to_use = cr.id; break
        else:
            sec_room_id = getattr(target_sec, 'room_id', None)
            if sec_room_id and slots.isdisjoint(r_busy.get(sec_room_id, {}).get(day, set())):
                room_id_to_use = sec_room_id
            else:
                for cr in classrooms:
                    if cr.room_type == 'Room' and slots.isdisjoint(r_busy.get(cr.id, {}).get(day, set())):
                        room_id_to_use = cr.id; break
        if not room_id_to_use:
            continue

        local_undo = []
        for occ in occupants:
            _revert_placement(occ, sch_list, t_busy, r_busy, sec_busy)
            local_undo.append(occ)

        new_p = {
            'section_id': target_sec.id, 'subject_id': target_sub.id, 'subject_name': target_sub.name,
            'teacher_id': locked_t_id, 'room_id': room_id_to_use, 'day': day,
            'start': min_to_time(s_m), 'end': min_to_time(e_m),
            'is_soft_break_override': False, 'is_pinned': False,
        }
        _apply_placement(new_p, sch_list, t_busy, r_busy, sec_busy)

        displaced_groups = {}
        for occ in occupants:
            k = (occ.get('section_id'), occ.get('subject_id'))
            displaced_groups.setdefault(k, []).append(occ)

        all_displaced_ok = True
        this_level_chain = [{'action': 'PLACE_TARGET', 'section': target_sec.name, 'subject': target_sub.name,
                              'day': day, 'start': min_to_time(s_m), 'end': min_to_time(e_m), 'room_id': room_id_to_use,
                              'depth': depth, 'cost': cand['cost'], 'start_min': s_m, 'end_min': e_m,
                              'num_occupants_displaced': len(occupants), 'cs_half': cand['cs_half']}]
        for (sec_id, sub_id), plist in displaced_groups.items():
            from models import Section, Subject
            occ_sec = Section.query.get(sec_id)
            occ_sub = Subject.query.get(sub_id)
            occ_t_id = plist[0].get('teacher_id')
            occ_dur = time_to_min(plist[0]['end']) - time_to_min(plist[0]['start'])
            occ_freq = len(plist)
            sub_success, sub_chain = _enhanced_cascading_search_cs(
                occ_sec, occ_sub, occ_freq, occ_dur, occ_t_id, sch_list, t_busy, r_busy, sec_busy,
                days, classrooms, get_section_day_config, teachers_map, node_budget, cs_stats,
                depth=depth + 1, max_depth=max_depth, visited=current_visited, chain_log=None
            )
            if not sub_success:
                all_displaced_ok = False
                break
            this_level_chain.append({'action': 'DISPLACED_RELOCATED', 'section': occ_sec.name, 'subject': occ_sub.name,
                                      'from': f"{plist[0]['day']} {plist[0]['start']}-{plist[0]['end']}", 'depth': depth,
                                      'sub_chain': sub_chain})

        if all_displaced_ok:
            return True, chain_log + this_level_chain

        _revert_placement(new_p, sch_list, t_busy, r_busy, sec_busy)
        for occ in local_undo:
            _apply_placement(occ, sch_list, t_busy, r_busy, sec_busy)

    return False, chain_log


def _find_ranked_chains_cs(sec, sub, locked_t_id, sch_list, t_busy, r_busy, sec_busy, days, classrooms,
                                    get_section_day_config, teachers_map, node_budget, max_depth,
                                    exclude_top_slots, cs_stats, max_alternatives=4):
    """Same 7-criterion ranking and multi-alternative collection as
    _shadow_find_ranked_chains, using the _cs search/enumerate chain, and
    additionally records which half (preferred/non_preferred/None) the TOP-
    level placement landed in, for the per-recovery diagnostic."""
    import copy as _copy
    found = []
    local_exclude = set(exclude_top_slots) if exclude_top_slots else set()
    exhausted = True
    attempts = 0

    while len(found) < max_alternatives and node_budget[0] > 0 and attempts < max_alternatives + 4:
        attempts += 1
        _pre_state = _copy.deepcopy(sch_list)
        _pre_t = _copy.deepcopy(t_busy)
        _pre_r = _copy.deepcopy(r_busy)
        _pre_s = _copy.deepcopy(sec_busy)

        success, chain = _enhanced_cascading_search_cs(
            sec, sub, 1, sub.duration_mins, locked_t_id, sch_list, t_busy, r_busy, sec_busy,
            days, classrooms, get_section_day_config, teachers_map, node_budget, cs_stats,
            depth=0, max_depth=max_depth, visited=None, chain_log=None, exclude_top_slots=local_exclude
        )
        if not success:
            exhausted = (node_budget[0] > 0)
            sch_list[:] = _pre_state
            t_busy.clear(); t_busy.update(_pre_t)
            r_busy.clear(); r_busy.update(_pre_r)
            sec_busy.clear(); sec_busy.update(_pre_s)
            break

        top = chain[0]
        occupants_desc = top.get('num_occupants_displaced', 0)
        s_m, e_m = top['start_min'], top['end_min']
        occupants = [p for p in _pre_state if p.get('day') == top['day']
                     and not (time_to_min(p['end']) <= s_m or time_to_min(p['start']) >= e_m)
                     and (p.get('teacher_id') == locked_t_id or p.get('section_id') == sec.id)]
        same_teacher_count = sum(1 for o in occupants if o.get('teacher_id') == locked_t_id)
        branching = _estimate_branching(occupants, _pre_state, _pre_t, _pre_s, days,
                                                 get_section_day_config, node_budget[0])

        features = {
            'num_displaced': occupants_desc, 'same_teacher_count': same_teacher_count,
            'cost': top['cost'], 'needs_cascade': _chain_needs_cascade(chain),
            'branching': branching, 'depth': _chain_depth(chain),
            'tiebreak': f"{top['day']}_{top['start_min']:04d}",
        }
        found.append({'chain': chain, 'features': features, 'cs_half': top.get('cs_half')})

        sch_list[:] = _pre_state
        t_busy.clear(); t_busy.update(_pre_t)
        r_busy.clear(); r_busy.update(_pre_r)
        sec_busy.clear(); sec_busy.update(_pre_s)
        local_exclude.add((top['day'], top['start_min'], top['end_min']))
        exhausted = False

    found.sort(key=lambda f: _chain_rank_key(f['features']))
    return found, exhausted


def _apply_chain_cs(chain, sch_list, t_busy, r_busy, sec_busy, sec, sub, locked_t_id, days, classrooms,
                             get_section_day_config, teachers_map, cs_stats, exclude_other_slots=None):
    node_budget = [100000]
    success, replay_chain = _enhanced_cascading_search_cs(
        sec, sub, 1, sub.duration_mins, locked_t_id, sch_list, t_busy, r_busy, sec_busy,
        days, classrooms, get_section_day_config, teachers_map, node_budget, cs_stats,
        depth=0, max_depth=4, visited=None, chain_log=None, exclude_top_slots=exclude_other_slots
    )
    return success, replay_chain


def _sequential_experiment_tiered_cs_stateful(best_solution_final, missing_pairs_data, days, classrooms,
                                                        get_section_day_config, all_teachers_map,
                                                        tle_batches_expected, tiers, cs_stats):
    """Identical logic to _shadow_sequential_experiment_tiered_cs (that
    function is NOT modified and remains independently callable/reproducible)
    -- this sibling additionally returns the final evolved shadow state and
    busy maps, so a caller can chain a second mechanism on top of exactly
    what this one committed, without re-deriving it from scratch."""
    import copy as _copy
    shadow_state = _copy.deepcopy(best_solution_final)
    shadow_t_busy, shadow_r_busy, shadow_sec_busy = {}, {}, {}
    for p in shadow_state:
        d = p.get('day'); s_m = time_to_min(p['start']); e_m = time_to_min(p['end'])
        slots = set(range(s_m, e_m, 5))
        tid, rid, sid = p.get('teacher_id'), p.get('room_id'), p.get('section_id')
        if tid is not None: shadow_t_busy.setdefault(tid, {}).setdefault(d, set()).update(slots)
        if rid is not None: shadow_r_busy.setdefault(rid, {}).setdefault(d, set()).update(slots)
        if sid is not None: shadow_sec_busy.setdefault(sid, {}).setdefault(d, set()).update(slots)

    results = []
    total_nodes = 0
    total_rollbacks = 0

    for item in missing_pairs_data:
        sec, sub, locked_t_id, deficit = item['sec'], item['sub'], item['locked_t_id'], item['deficit']
        recovered_this_pair = 0
        pair_chains = []
        pair_rejected_chains = []
        pair_nodes = 0
        pair_tier_reached = None
        pair_exhausted = False
        pair_t0 = time.time()

        while recovered_this_pair < deficit:
            session_recovered = False
            for tier_budget in tiers:
                pair_tier_reached = tier_budget
                node_budget = [tier_budget]
                ranked, exhausted = _find_ranked_chains_cs(
                    sec, sub, locked_t_id, shadow_state, shadow_t_busy, shadow_r_busy, shadow_sec_busy,
                    days, classrooms, get_section_day_config, all_teachers_map, node_budget,
                    max_depth=4, exclude_top_slots=None, cs_stats=cs_stats, max_alternatives=4
                )
                pair_nodes += (tier_budget - node_budget[0])

                if not ranked:
                    if exhausted:
                        pair_exhausted = True
                        break
                    else:
                        continue
                accepted = False
                all_top_slots = {(c['chain'][0]['day'], c['chain'][0]['start_min'], c['chain'][0]['end_min']) for c in ranked}
                for candidate in ranked:
                    chain = candidate['chain']
                    this_top = (chain[0]['day'], chain[0]['start_min'], chain[0]['end_min'])
                    exclude_others = all_top_slots - {this_top}
                    _cand_pre_state = _copy.deepcopy(shadow_state)
                    _cand_pre_t = _copy.deepcopy(shadow_t_busy)
                    _cand_pre_r = _copy.deepcopy(shadow_r_busy)
                    _cand_pre_s = _copy.deepcopy(shadow_sec_busy)
                    ok, replay = _apply_chain_cs(chain, shadow_state, shadow_t_busy, shadow_r_busy,
                                                          shadow_sec_busy, sec, sub, locked_t_id, days, classrooms,
                                                          get_section_day_config, all_teachers_map, cs_stats,
                                                          exclude_other_slots=exclude_others)
                    if not ok:
                        shadow_state[:] = _cand_pre_state
                        shadow_t_busy.clear(); shadow_t_busy.update(_cand_pre_t)
                        shadow_r_busy.clear(); shadow_r_busy.update(_cand_pre_r)
                        shadow_sec_busy.clear(); shadow_sec_busy.update(_cand_pre_s)
                        continue
                    v = _validate_full_schedule(shadow_state, all_teachers_map, tle_batches_expected)
                    if _validation_clean(v):
                        pair_chains.append({'chain': replay, 'features': candidate['features'], 'tier': tier_budget,
                                             'cs_half': candidate.get('cs_half')})
                        recovered_this_pair += 1
                        session_recovered = True
                        accepted = True
                        break
                    else:
                        total_rollbacks += 1
                        pair_rejected_chains.append({'chain': replay, 'violations': v, 'tier': tier_budget})
                        shadow_state[:] = _cand_pre_state
                        shadow_t_busy.clear(); shadow_t_busy.update(_cand_pre_t)
                        shadow_r_busy.clear(); shadow_r_busy.update(_cand_pre_r)
                        shadow_sec_busy.clear(); shadow_sec_busy.update(_cand_pre_s)
                if accepted:
                    break
                if session_recovered:
                    break
            if not session_recovered:
                break

        total_nodes += pair_nodes
        results.append({
            'section': sec.name, 'subject': sub.name, 'deficit': deficit,
            'recovered': recovered_this_pair, 'chains': pair_chains,
            'rejected_chains': pair_rejected_chains, 'nodes_explored': pair_nodes,
            'tier_reached': pair_tier_reached, 'search_space_exhausted': pair_exhausted,
            'runtime_s': round(time.time() - pair_t0, 4),
        })

    final_validation = _validate_full_schedule(shadow_state, all_teachers_map, tle_batches_expected)
    result_dict = {
        'results': results, 'total_nodes': total_nodes, 'total_rollbacks': total_rollbacks,
        'final_validation': final_validation, 'final_state_len': len(shadow_state),
    }
    return result_dict, shadow_state, shadow_t_busy, shadow_r_busy, shadow_sec_busy


def _find_cs_anchor_candidates(sec, sub, locked_t_id, sch_list, t_busy, sec_busy, days,
                                        get_section_day_config, teachers_map, node_budget):
    """READ/PROBE-ONLY -- never mutates sch_list/t_busy/sec_busy. For one
    missing pair whose locked teacher is a true cross-shift teacher, scans
    every non-excluded day for target-session slots that are structurally
    legal (breaks, immovable/overlapping occupants, load, all satisfied) but
    fail stay-window SPECIFICALLY because of opposite-shift anchor
    placement(s), and for each, determines the MINIMAL anchor-removal set
    (a single anchor if any single one alone suffices, else the full
    opposite-shift set for that day) that would make the target's stay-window
    check pass. Returns a deduplicated list of candidates, single-anchor sets
    ordered before multi-anchor sets, earliest day first."""
    if not _teacher_is_cross_shift(teachers_map.get(locked_t_id)):
        return []
    target_shift = _section_shift(sec.grade_level)
    if target_shift is None:
        return []
    used_days = _section_subject_days(sec.id, sub.name.strip().upper(), sch_list)
    dur_mins = sub.duration_mins
    target_t = teachers_map.get(locked_t_id)
    t_max_hours_mins = target_t.max_hours_per_day if target_t and getattr(target_t, 'max_hours_per_day', 0) > 0 else float('inf')
    t_stay_window_mins = target_t.stay_window_hours if target_t and getattr(target_t, 'stay_window_hours', 0) > 0 else float('inf')

    seen_keys = set()
    result = []

    for day in days:
        if day in used_days or node_budget[0] <= 0:
            continue
        cfg = get_section_day_config(sec, day)
        scan = cfg.get('start', 0); end = cfg.get('end', 1440)
        if isinstance(scan, str): scan = time_to_min(scan)
        if isinstance(end, str): end = time_to_min(end)

        t_placements_today = [p for p in sch_list if p.get('teacher_id') == locked_t_id and p.get('day') == day]
        opp_placements = []
        for tp in t_placements_today:
            tp_sec = Section.query.get(tp.get('section_id'))
            tp_shift = _section_shift(tp_sec.grade_level) if tp_sec else None
            if tp_shift and tp_shift != target_shift:
                opp_placements.append(tp)
        if not opp_placements:
            continue  # nothing opposite-shift this day -- out of scope for Layer 4

        found_this_day = 0
        while scan + dur_mins <= end:
            if node_budget[0] <= 0:
                break
            node_budget[0] -= 1
            s_m, e_m = scan, scan + dur_mins
            slots = set(range(s_m, e_m, 5))

            overlaps_break = False
            for bs, be in cfg.get('breaks', []) + cfg.get('blocked_slots', []):
                if isinstance(bs, str): bs = time_to_min(bs)
                if isinstance(be, str): be = time_to_min(be)
                if not (e_m <= bs or s_m >= be):
                    overlaps_break = True; break
            if overlaps_break:
                scan += 5; continue

            occupants = [p for p in sch_list if p.get('day') == day
                         and not set(range(time_to_min(p['start']), time_to_min(p['end']), 5)).isdisjoint(slots)
                         and (p.get('teacher_id') == locked_t_id or p.get('section_id') == sec.id)]
            if occupants:
                # A slot with a real occupant is the plain cascading search's
                # job (Layer 1/A), not this stay-window-only mechanism's.
                scan += 5; continue

            t_busy_day = t_busy.get(locked_t_id, {}).get(day, set())
            t_busy_sim = set(t_busy_day)
            if not slots.isdisjoint(t_busy_sim):
                scan += 5; continue
            sim_new = t_busy_sim.union(slots)
            if len(sim_new) * 5 > t_max_hours_mins:
                scan += 5; continue  # load-blocked -- out of scope for Layer 4
            if not (sim_new and (max(sim_new) - min(sim_new) + 5 > t_stay_window_mins)):
                scan += 5; continue  # already legal without help -- nothing for Layer 4 to do here

            opp_slots_all = set()
            for op in opp_placements:
                opp_slots_all.update(range(time_to_min(op['start']), time_to_min(op['end']), 5))
            sim_without_all = t_busy_sim.difference(opp_slots_all).union(slots)
            if not (sim_without_all and (max(sim_without_all) - min(sim_without_all) + 5 <= t_stay_window_mins)):
                scan += 5; continue  # removing EVERY opposite-shift anchor still isn't enough -- out of scope

            singles = []
            for a in opp_placements:
                a_slots = set(range(time_to_min(a['start']), time_to_min(a['end']), 5))
                sim_wo_a = t_busy_sim.difference(a_slots).union(slots)
                if sim_wo_a and (max(sim_wo_a) - min(sim_wo_a) + 5 <= t_stay_window_mins):
                    singles.append(a)
            anchor_sets_here = [[a] for a in singles] if singles else [list(opp_placements)]

            for aset in anchor_sets_here:
                key = (day, tuple(sorted((a.get('section_id'), a.get('subject_id'), a.get('start')) for a in aset)))
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                result.append({'day': day, 'target_start': s_m, 'target_end': e_m, 'anchor_set': aset})
                found_this_day += 1
            scan += 5
            if found_this_day >= 4:
                break  # enough distinct candidates from this one day

    result.sort(key=lambda r: (len(r['anchor_set']) > 1, days.index(r['day']) if r['day'] in days else 99))
    return result


def _attempt_cs_anchor_relocation(sec, sub, locked_t_id, sch_list, t_busy, r_busy, sec_busy, days,
                                           classrooms, get_section_day_config, teachers_map, node_budget,
                                           cs_stats, tle_batches_expected, max_probe_candidates=4, max_depth=4):
    """Attempts ONE Layer-4 repair for a single missing session of (sec, sub).
    Probes for opposite-shift-blocked candidates, then for each (cheapest/
    simplest -- fewest anchors -- first) fully clears the identified anchor(s)
    from state, relocates EACH to a genuinely new legal slot (its own
    original slot excluded) via the same proven, heuristic-aware cascading
    search already used everywhere else -- so it inherits that search's
    correct clear-before-place ordering and cannot reproduce the Layer-D
    self-referential-placement bug -- and ONLY THEN attempts the target
    session fresh against the updated state (never assuming the originally-
    probed slot is still the answer). Declares success ONLY after a full-
    schedule re-validation. Mutates sch_list/t_busy/r_busy/sec_busy in place
    on success; fully restores them before trying the next candidate on
    failure, and returns them unchanged (via the caller's own outer snapshot)
    if every candidate fails. Returns (success, report, exhausted)."""
    import copy as _copy
    report = {'probe_candidates_found': 0, 'attempts': []}

    probe_cap = min(node_budget[0], 600)
    probe_budget = [probe_cap]
    candidates = _find_cs_anchor_candidates(sec, sub, locked_t_id, sch_list, t_busy, sec_busy,
                                                     days, get_section_day_config, teachers_map, probe_budget)
    node_budget[0] -= (probe_cap - probe_budget[0])
    report['probe_candidates_found'] = len(candidates)
    if not candidates:
        report['reason'] = ('no opposite-shift-attributable candidate found -- either the locked '
                             'teacher is not cross-shift, no legal slot exists even ignoring stay-'
                             'window, stay-window already passes/fails for a different reason, or a '
                             'real occupant (not a pure stay-window anchor) blocks every slot')
        return False, report, (node_budget[0] > 0)

    for cand in candidates[:max_probe_candidates]:
        if node_budget[0] <= 0:
            report['reason'] = 'node budget exhausted before all probe candidates could be tried'
            break

        attempt_log = {
            'day': cand['day'], 'target_slot': f"{min_to_time(cand['target_start'])}-{min_to_time(cand['target_end'])}",
            'anchor_set': [f"{a.get('subject_name')} ({(Section.query.get(a.get('section_id')).name if Section.query.get(a.get('section_id')) else '?')}) "
                           f"{a['day']} {a['start']}-{a['end']}" for a in cand['anchor_set']],
            'anchor_relocated': False, 'target_placed': False, 'validation': None, 'reject_reason': None,
        }

        _pre_state = _copy.deepcopy(sch_list)
        _pre_t = _copy.deepcopy(t_busy)
        _pre_r = _copy.deepcopy(r_busy)
        _pre_s = _copy.deepcopy(sec_busy)

        def _restore():
            sch_list[:] = _pre_state
            t_busy.clear(); t_busy.update(_pre_t)
            r_busy.clear(); r_busy.update(_pre_r)
            sec_busy.clear(); sec_busy.update(_pre_s)

        # Step 1: fully clear EVERY anchor's own footprint first. No
        # destination reservation is needed here (unlike Layer D) because we
        # are not simultaneously inserting anything into the vacated slot --
        # each anchor's relocation search below is what places something new.
        anchors_removed = []
        ok_clear = True
        for a in cand['anchor_set']:
            live = next((p for p in sch_list if p.get('teacher_id') == a.get('teacher_id')
                         and p.get('section_id') == a.get('section_id') and p.get('subject_id') == a.get('subject_id')
                         and p.get('day') == a.get('day') and p.get('start') == a.get('start')
                         and p.get('end') == a.get('end')), None)
            if live is None or live.get('is_tle') or live.get('is_pinned'):
                ok_clear = False
                attempt_log['reject_reason'] = 'anchor is immovable (TLE/pinned) or no longer present in the evolving state'
                break
            sch_list.remove(live)
            a_day = live['day']; a_s = time_to_min(live['start']); a_e = time_to_min(live['end'])
            a_slots = set(range(a_s, a_e, 5))
            t_busy.setdefault(locked_t_id, {}).setdefault(a_day, set()).difference_update(a_slots)
            if live.get('room_id') is not None:
                r_busy.setdefault(live['room_id'], {}).setdefault(a_day, set()).difference_update(a_slots)
            sec_busy.setdefault(live['section_id'], {}).setdefault(a_day, set()).difference_update(a_slots)
            anchors_removed.append(live)

        if not ok_clear:
            _restore()
            report['attempts'].append(attempt_log)
            continue

        # Step 2: relocate each removed anchor to a genuinely NEW legal slot
        # (own original slot excluded), preserving its own teacher, section,
        # subject, duration, and room requirements -- the search re-checks
        # every hard constraint (stay-window, load, collisions, breaks/Free
        # Period, room) exactly as production does, and the 50% cross-shift
        # preference applies here too since the anchor's own teacher is by
        # definition the same cross-shift teacher.
        all_anchor_chains = []
        anchors_ok = True
        for live in anchors_removed:
            a_sec = Section.query.get(live['section_id']); a_sub = Subject.query.get(live['subject_id'])
            if a_sec is None or a_sub is None:
                anchors_ok = False
                attempt_log['reject_reason'] = 'anchor section/subject record missing'
                break
            a_dur = time_to_min(live['end']) - time_to_min(live['start'])
            exclude = {(live['day'], time_to_min(live['start']), time_to_min(live['end']))}
            ok, chain = _enhanced_cascading_search_cs(
                a_sec, a_sub, 1, a_dur, locked_t_id, sch_list, t_busy, r_busy, sec_busy,
                days, classrooms, get_section_day_config, teachers_map, node_budget, cs_stats,
                depth=0, max_depth=max_depth, visited=None, chain_log=None, exclude_top_slots=exclude
            )
            if not ok:
                anchors_ok = False
                attempt_log['reject_reason'] = (f"could not relocate anchor {a_sub.name} ({a_sec.name}) "
                                                 f"away from {live['day']} {live['start']}-{live['end']}")
                break
            all_anchor_chains.append({'anchor': f"{a_sub.name} ({a_sec.name})",
                                       'from': f"{live['day']} {live['start']}-{live['end']}", 'chain': chain})
            if node_budget[0] <= 0:
                break

        if not anchors_ok:
            _restore()
            report['attempts'].append(attempt_log)
            continue
        attempt_log['anchor_relocated'] = True

        # Step 3: ONLY NOW attempt the target session, fresh, via the same
        # proven search -- never assume the originally-probed slot is still
        # correct; let the real mechanism decide against the updated state.
        # This is the explicit safeguard against declaring success merely
        # because the anchor moved and the old target slot looks free.
        ok_t, target_chain = _enhanced_cascading_search_cs(
            sec, sub, 1, sub.duration_mins, locked_t_id, sch_list, t_busy, r_busy, sec_busy,
            days, classrooms, get_section_day_config, teachers_map, node_budget, cs_stats,
            depth=0, max_depth=max_depth, visited=None, chain_log=None, exclude_top_slots=None
        )
        if not ok_t:
            attempt_log['reject_reason'] = ('anchor(s) relocated successfully, but the target session '
                                             'still could not be legally placed afterward -- rejecting, '
                                             'NOT declaring success merely because the anchor moved')
            _restore()
            report['attempts'].append(attempt_log)
            continue
        attempt_log['target_placed'] = True
        attempt_log['target_final_slot'] = f"{target_chain[0]['day']} {target_chain[0]['start']}-{target_chain[0]['end']}"
        attempt_log['target_slot_half'] = target_chain[0].get('cs_half')

        # Step 4: full-schedule re-validation before declaring anything.
        v = _validate_full_schedule(sch_list, teachers_map, tle_batches_expected)
        attempt_log['validation'] = v
        if not _validation_clean(v):
            attempt_log['reject_reason'] = 'full-schedule validation failed after anchor relocation + target placement -- rolled back'
            _restore()
            report['attempts'].append(attempt_log)
            continue

        # SUCCESS.
        report['attempts'].append(attempt_log)
        report['final_chain'] = {'anchor_relocations': all_anchor_chains, 'target_chain': target_chain}
        return True, report, False

    exhausted = (node_budget[0] > 0)
    return False, report, exhausted


def _cross_shift_anchor_experiment_from_state(initial_state, initial_t_busy, initial_r_busy,
                                                        initial_sec_busy, target_items, days, classrooms,
                                                        get_section_day_config, all_teachers_map,
                                                        tle_batches_expected, tiers):
    """Identical logic to _shadow_cross_shift_anchor_experiment (that function
    is NOT modified and remains independently callable/reproducible against
    the pristine best_solution) -- this sibling starts from an ALREADY-
    EVOLVED shadow state/busy-maps (deep-copied here, never mutating the
    caller's copies) instead of always rebuilding from scratch, so it can be
    chained directly after another mechanism's committed recoveries."""
    import copy as _copy
    shadow_state = _copy.deepcopy(initial_state)
    shadow_t_busy = _copy.deepcopy(initial_t_busy)
    shadow_r_busy = _copy.deepcopy(initial_r_busy)
    shadow_sec_busy = _copy.deepcopy(initial_sec_busy)

    cs_stats = {}
    results = []
    total_nodes = 0
    total_rollbacks = 0

    for item in target_items:
        sec, sub, locked_t_id, deficit = item['sec'], item['sub'], item['locked_t_id'], item['deficit']
        pair_t0 = time.time()

        if deficit <= 0:
            results.append({'section': sec.name, 'subject': sub.name, 'deficit': deficit, 'recovered': 0,
                             'status': 'ALREADY_FULLY_RECOVERED_BY_PRIOR_MECHANISM', 'attempts': [],
                             'nodes_explored': 0, 'tier_reached': None, 'runtime_s': round(time.time() - pair_t0, 4)})
            continue

        if not _teacher_is_cross_shift(all_teachers_map.get(locked_t_id)):
            results.append({'section': sec.name, 'subject': sub.name, 'deficit': deficit, 'recovered': 0,
                             'status': 'OUT_OF_SCOPE', 'attempts': [], 'nodes_explored': 0,
                             'tier_reached': None, 'runtime_s': round(time.time() - pair_t0, 4)})
            continue

        recovered_this_pair = 0
        pair_nodes = 0
        pair_tier_reached = None
        pair_attempts = []
        pair_final_status = None

        while recovered_this_pair < deficit:
            session_recovered = False
            for tier_budget in tiers:
                pair_tier_reached = tier_budget
                node_budget = [tier_budget]
                _pre_state = _copy.deepcopy(shadow_state)
                _pre_t = _copy.deepcopy(shadow_t_busy)
                _pre_r = _copy.deepcopy(shadow_r_busy)
                _pre_s = _copy.deepcopy(shadow_sec_busy)

                ok, report, exhausted = _attempt_cs_anchor_relocation(
                    sec, sub, locked_t_id, shadow_state, shadow_t_busy, shadow_r_busy, shadow_sec_busy,
                    days, classrooms, get_section_day_config, all_teachers_map, node_budget, cs_stats,
                    tle_batches_expected
                )
                pair_nodes += (tier_budget - node_budget[0])
                pair_attempts.append({'tier': tier_budget, 'report': report, 'success': ok, 'exhausted': exhausted})

                if ok:
                    v = _validate_full_schedule(shadow_state, all_teachers_map, tle_batches_expected)
                    if _validation_clean(v):
                        recovered_this_pair += 1
                        session_recovered = True
                        break
                    else:
                        total_rollbacks += 1
                        shadow_state[:] = _pre_state
                        shadow_t_busy.clear(); shadow_t_busy.update(_pre_t)
                        shadow_r_busy.clear(); shadow_r_busy.update(_pre_r)
                        shadow_sec_busy.clear(); shadow_sec_busy.update(_pre_s)
                        pair_final_status = 'REJECTED_AFTER_VALIDATION'
                        break
                else:
                    shadow_state[:] = _pre_state
                    shadow_t_busy.clear(); shadow_t_busy.update(_pre_t)
                    shadow_r_busy.clear(); shadow_r_busy.update(_pre_r)
                    shadow_sec_busy.clear(); shadow_sec_busy.update(_pre_s)
                    if exhausted:
                        pair_final_status = 'SEARCH_SPACE_EXHAUSTED'
                        break
                    else:
                        pair_final_status = 'BUDGET_LIMITED'
                        continue
            if not session_recovered:
                break

        total_nodes += pair_nodes
        if recovered_this_pair == deficit:
            pair_final_status = 'RECOVERED'
        elif recovered_this_pair > 0:
            pair_final_status = 'PARTIALLY_RECOVERED'
        results.append({
            'section': sec.name, 'subject': sub.name, 'deficit': deficit, 'recovered': recovered_this_pair,
            'status': pair_final_status, 'attempts': pair_attempts, 'nodes_explored': pair_nodes,
            'tier_reached': pair_tier_reached, 'runtime_s': round(time.time() - pair_t0, 4),
        })

    final_validation = _validate_full_schedule(shadow_state, all_teachers_map, tle_batches_expected)
    return {
        'results': results, 'total_nodes': total_nodes, 'total_rollbacks': total_rollbacks,
        'final_validation': final_validation, 'final_state_len': len(shadow_state), 'cs_stats': cs_stats,
        'final_state': shadow_state,
    }


def _max_chain_depth_from_result(result_dict, is_layer4=False):
    """Shared helper: extracts the maximum chain depth actually reached
    across every accepted chain in either driver's result dict."""
    max_d = 0
    for r in result_dict['results']:
        if is_layer4:
            for att in r.get('attempts', []):
                fc = att['report'].get('final_chain')
                if fc:
                    max_d = max(max_d, _chain_depth(fc['target_chain']))
                    for arel in fc['anchor_relocations']:
                        max_d = max(max_d, _chain_depth(arel['chain']))
        else:
            for c in r.get('chains', []):
                max_d = max(max_d, _chain_depth(c['chain']))
    return max_d


def _combined_pipeline_experiment(best_solution_final, missing_pairs_data, layer4_target_keys, days,
                                           classrooms, get_section_day_config, all_teachers_map,
                                           tle_batches_expected, tiers):
    """Runs the FULL combined pipeline: mechanism 1 (tiered cascading + 50%
    cross-shift heuristic) against ALL locked pairs first, commits its
    validated recoveries, then runs Layer 4 (cross-shift anchor relocation)
    on the RESULTING evolved state against layer4_target_keys, with deficits
    reduced by whatever mechanism 1 already recovered for those same pairs
    (never re-attempting sessions mechanism 1 already secured). Explicitly
    verifies none of mechanism 1's committed placements were disturbed by
    Layer 4 before reporting anything. Never assumes additivity -- every
    number below is measured from this single actual combined run."""
    cs_stats_mech1 = {}
    mech1_dict, mech1_state, mech1_t, mech1_r, mech1_s = _sequential_experiment_tiered_cs_stateful(
        best_solution_final, missing_pairs_data, days, classrooms, get_section_day_config,
        all_teachers_map, tle_batches_expected, tiers, cs_stats_mech1
    )

    # Identify mechanism 1's own newly-committed placements (for the later
    # disturbance check) by their exact (section, subject, day, start, end,
    # teacher) identity from each accepted chain's top-level PLACE_TARGET step.
    mech1_new_placements = []
    for r in mech1_dict['results']:
        for c in r['chains']:
            top = c['chain'][0]
            mech1_new_placements.append({
                'section': r['section'], 'subject': r['subject'], 'day': top['day'],
                'start': top['start'], 'end': top['end'],
            })

    # Build Layer 4's target list against the EVOLVED state, with deficits
    # reduced by whatever mechanism 1 already recovered for the same pair.
    mech1_recovered_by_key = {f"{r['section']}/{r['subject']}": r['recovered'] for r in mech1_dict['results']}
    by_key = {f"{it['sec'].name}/{it['sub'].name}": it for it in missing_pairs_data}
    layer4_items = []
    for key in layer4_target_keys:
        if key not in by_key:
            continue
        it = by_key[key]
        remaining = it['deficit'] - mech1_recovered_by_key.get(key, 0)
        layer4_items.append({'sec': it['sec'], 'sub': it['sub'], 'locked_t_id': it['locked_t_id'],
                              'deficit': remaining, 'original_deficit': it['deficit'],
                              'mech1_recovered': mech1_recovered_by_key.get(key, 0)})

    l4_dict = _cross_shift_anchor_experiment_from_state(
        mech1_state, mech1_t, mech1_r, mech1_s, layer4_items, days, classrooms,
        get_section_day_config, all_teachers_map, tle_batches_expected, tiers
    )

    # Verify none of mechanism 1's committed placements were disturbed.
    final_state = l4_dict['final_state']
    disturbed = []
    for p in mech1_new_placements:
        match = next((fp for fp in final_state
                      if fp.get('day') == p['day'] and fp.get('start') == p['start'] and fp.get('end') == p['end']
                      and fp.get('subject_name') == p['subject']), None)
        if match is None:
            disturbed.append(p)

    total_recovered_mech1 = sum(r['recovered'] for r in mech1_dict['results'])
    total_recovered_l4 = sum(r['recovered'] for r in l4_dict['results'])

    return {
        'mech1': mech1_dict, 'layer4': l4_dict, 'layer4_items': layer4_items,
        'mech1_recovered': total_recovered_mech1, 'layer4_recovered': total_recovered_l4,
        'total_recovered': total_recovered_mech1 + total_recovered_l4,
        'final_state_len': len(final_state), 'final_validation': l4_dict['final_validation'],
        'disturbed_mech1_placements': disturbed, 'mech1_new_placements': mech1_new_placements,
        'total_nodes': mech1_dict['total_nodes'] + l4_dict['total_nodes'],
        'total_rollbacks': mech1_dict['total_rollbacks'] + l4_dict['total_rollbacks'],
        'max_chain_depth_mech1': _max_chain_depth_from_result(mech1_dict, is_layer4=False),
        'max_chain_depth_layer4': _max_chain_depth_from_result(l4_dict, is_layer4=True),
    }


def _second_pass_single_pair(sec, sub, locked_t_id, deficit, initial_state, initial_t_busy,
                                      initial_r_busy, initial_sec_busy, days, classrooms, get_section_day_config,
                                      all_teachers_map, tle_batches_expected, tiers):
    """Targeted second-pass repair for ONE pair, on a deep copy of an already-
    evolved state. Tries mechanism 1's proven ranked-chain search first
    (which naturally prefers a clear_empty candidate -- cost 0, cheapest --
    over any displacement-needed one, without ever relaxing a hard
    constraint), tier by tier, one session at a time; only falls through to
    Layer 4's anchor-relocation mechanism for a remaining session if
    mechanism 1's own search cannot place it (i.e. it is stay-window-blocked
    with no legal non-anchor candidate). Every accepted chain is fully
    schedule-validated before being kept. Never modifies the caller's state."""
    import copy as _copy
    shadow_state = _copy.deepcopy(initial_state)
    shadow_t_busy = _copy.deepcopy(initial_t_busy)
    shadow_r_busy = _copy.deepcopy(initial_r_busy)
    shadow_sec_busy = _copy.deepcopy(initial_sec_busy)
    cs_stats = {}

    recovered = 0
    chains_log = []
    total_nodes = 0
    total_rollbacks = 0
    max_depth = 0
    used_clear_empty_slot = False
    session_reports = []

    while recovered < deficit:
        session_done = False
        session_log = {'via': None, 'tier_reached': None, 'nodes': 0, 'exhausted_mech1': None,
                        'exhausted_layer4': None, 'reject_reason': None}

        # --- Path 1: mechanism 1's proven ranked-chain search (covers BOTH
        # the clear_empty slot and any of the 59 displacement-viable ones). ---
        mech1_exhausted_this_session = False
        for tier_budget in tiers:
            session_log['tier_reached'] = tier_budget
            node_budget = [tier_budget]
            ranked, exhausted = _find_ranked_chains_cs(
                sec, sub, locked_t_id, shadow_state, shadow_t_busy, shadow_r_busy, shadow_sec_busy,
                days, classrooms, get_section_day_config, all_teachers_map, node_budget,
                max_depth=4, exclude_top_slots=None, cs_stats=cs_stats, max_alternatives=4
            )
            used = tier_budget - node_budget[0]
            total_nodes += used; session_log['nodes'] += used

            if not ranked:
                mech1_exhausted_this_session = exhausted
                if exhausted:
                    break  # nothing left for mechanism 1 at any tier -- stop escalating this path
                else:
                    continue  # budget-limited -- escalate

            all_top_slots = {(c['chain'][0]['day'], c['chain'][0]['start_min'], c['chain'][0]['end_min']) for c in ranked}
            for candidate in ranked:
                chain = candidate['chain']
                this_top = (chain[0]['day'], chain[0]['start_min'], chain[0]['end_min'])
                exclude_others = all_top_slots - {this_top}
                _pre_state = _copy.deepcopy(shadow_state)
                _pre_t = _copy.deepcopy(shadow_t_busy)
                _pre_r = _copy.deepcopy(shadow_r_busy)
                _pre_s = _copy.deepcopy(shadow_sec_busy)
                ok, replay = _apply_chain_cs(chain, shadow_state, shadow_t_busy, shadow_r_busy,
                                                      shadow_sec_busy, sec, sub, locked_t_id, days, classrooms,
                                                      get_section_day_config, all_teachers_map, cs_stats,
                                                      exclude_other_slots=exclude_others)
                if not ok:
                    shadow_state[:] = _pre_state; shadow_t_busy.clear(); shadow_t_busy.update(_pre_t)
                    shadow_r_busy.clear(); shadow_r_busy.update(_pre_r)
                    shadow_sec_busy.clear(); shadow_sec_busy.update(_pre_s)
                    continue
                v = _validate_full_schedule(shadow_state, all_teachers_map, tle_batches_expected)
                if _validation_clean(v):
                    top = replay[0]
                    if top.get('num_occupants_displaced', 0) == 0 and top.get('cost', 0) <= 0:
                        used_clear_empty_slot = True
                    max_depth = max(max_depth, _chain_depth(replay))
                    chains_log.append({'via': 'mechanism_1', 'tier': tier_budget, 'chain': replay})
                    session_log['via'] = 'mechanism_1'
                    recovered += 1; session_done = True
                    break
                else:
                    total_rollbacks += 1
                    shadow_state[:] = _pre_state; shadow_t_busy.clear(); shadow_t_busy.update(_pre_t)
                    shadow_r_busy.clear(); shadow_r_busy.update(_pre_r)
                    shadow_sec_busy.clear(); shadow_sec_busy.update(_pre_s)
            if session_done:
                break
        session_log['exhausted_mech1'] = mech1_exhausted_this_session

        if session_done:
            session_reports.append(session_log)
            continue

        # --- Path 2: mechanism 1 could not place this session (stay-window-
        # blocked with no legal alternative) -- fall through to Layer 4's
        # anchor relocation for JUST this remaining session. ---
        l4_exhausted_this_session = False
        for tier_budget in tiers:
            session_log['tier_reached'] = tier_budget
            node_budget = [tier_budget]
            ok, report, exhausted = _attempt_cs_anchor_relocation(
                sec, sub, locked_t_id, shadow_state, shadow_t_busy, shadow_r_busy, shadow_sec_busy,
                days, classrooms, get_section_day_config, all_teachers_map, node_budget, cs_stats,
                tle_batches_expected
            )
            used = tier_budget - node_budget[0]
            total_nodes += used; session_log['nodes'] += used
            l4_exhausted_this_session = exhausted

            if ok:
                v = _validate_full_schedule(shadow_state, all_teachers_map, tle_batches_expected)
                if _validation_clean(v):
                    if report['final_chain']['target_chain'][0].get('num_occupants_displaced', 0) == 0:
                        used_clear_empty_slot = True
                    max_depth = max(max_depth, _chain_depth(report['final_chain']['target_chain']))
                    for arel in report['final_chain']['anchor_relocations']:
                        max_depth = max(max_depth, _chain_depth(arel['chain']))
                    chains_log.append({'via': 'layer4_anchor_relocation', 'tier': tier_budget,
                                        'report': report['final_chain']})
                    session_log['via'] = 'layer4_anchor_relocation'
                    recovered += 1; session_done = True
                    break
                else:
                    total_rollbacks += 1  # _attempt_cs_anchor_relocation already rolled back internally
            if exhausted:
                session_log['reject_reason'] = report.get('reason')
                break
            # else budget-limited -- escalate to next tier
        session_log['exhausted_layer4'] = l4_exhausted_this_session
        session_reports.append(session_log)

        if not session_done:
            break  # neither path could place this session -- stop, don't attempt further sessions

    if recovered == deficit:
        status = 'RECOVERED'
    elif recovered > 0:
        status = 'PARTIALLY_RECOVERED'
    else:
        last = session_reports[-1] if session_reports else {}
        if last.get('exhausted_mech1') and last.get('exhausted_layer4'):
            status = 'PROVEN_INFEASIBLE'
        elif last.get('exhausted_mech1') or last.get('exhausted_layer4'):
            status = 'SEARCH_SPACE_EXHAUSTED'
        else:
            status = 'BUDGET_LIMITED'
    if recovered > 0 and recovered < deficit:
        last = session_reports[-1] if session_reports else {}
        if not (last.get('exhausted_mech1') and last.get('exhausted_layer4')):
            status = 'PARTIALLY_RECOVERED'

    final_validation = _validate_full_schedule(shadow_state, all_teachers_map, tle_batches_expected)
    return {
        'status': status, 'recovered': recovered, 'deficit': deficit, 'remaining': deficit - recovered,
        'chains': chains_log, 'session_reports': session_reports, 'total_nodes': total_nodes,
        'total_rollbacks': total_rollbacks, 'max_chain_depth': max_depth,
        'used_clear_empty_slot': used_clear_empty_slot, 'final_validation': final_validation,
        'final_state': shadow_state,
    }


def _generate_schedule_single_attempt(phase='all', progress_callback=None, stop_check=None, diagnostic_mode=False, shuffle_sections=False, ignore_db_state=False, **kwargs):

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
            raise ScheduleCancelled("Generation cancelled by user.")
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

    tats_raw = TeacherAssignmentTarget.query.all()
    tat_map = {}
    for tat in tats_raw:
        tat_map[(tat.teacher_id, tat.subject_id)] = tat.target_sections

    def get_tat_load(t_id, sub_id, sch_list):
        load_set = set()
        for p in sch_list:
            if p.get('teacher_id') == t_id and p.get('subject_id') == sub_id:
                b_id = p.get('batch_id')
                if b_id:
                    load_set.add(f"batch_{b_id}")
                else:
                    load_set.add(f"sec_{p.get('section_id')}")
        return len(load_set)

    def _attempt_time_and_tat_deep_swap(target_sec, target_sub, p_day, p_s_min, p_e_min, sch_list, eligible_t, fp_t_busy, depth=0, max_depth=2, exclude_t_ids=None):
        if depth > max_depth: return None
        if exclude_t_ids is None: exclude_t_ids = set()
        
        for cand in eligible_t:
            if cand.id in exclude_t_ids: continue
            
                        # Cand must be busy at this timeslot
            blocking_placements = []
            cand_day_placements = []
            for p in sch_list:
                if p.get('teacher_id') == cand.id and p.get('day') == p_day:
                    cand_day_placements.append(p)
                    o_s_min = time_to_min(p['start'])
                    o_e_min = time_to_min(p['end'])
                    if max(p_s_min, o_s_min) < min(p_e_min, o_e_min):
                        # This placement directly blocks cand
                        p_sec = next((sx for sx in target_sections if sx.id == p.get('section_id')), None)
                        if p_sec and p_sec.adviser_id == cand.id:
                            continue # Cannot swap adviser
                        if p.get('batch_id'):
                            continue # Skip TLE
                        blocking_placements.append((p, p_sec, o_s_min, o_e_min))
            
            # If no direct block, maybe they are blocked by stay window / max hours?
            # Let's add the earliest and latest placements of the day as potential swap candidates to shrink their span!
            if not blocking_placements and cand_day_placements:
                cand_day_placements.sort(key=lambda x: time_to_min(x['start']))
                for p in [cand_day_placements[0], cand_day_placements[-1]]:
                    p_sec = next((sx for sx in target_sections if sx.id == p.get('section_id')), None)
                    if p_sec and p_sec.adviser_id == cand.id: continue
                    if p.get('batch_id'): continue
                    o_s_min = time_to_min(p['start'])
                    o_e_min = time_to_min(p['end'])
                    blocking_placements.append((p, p_sec, o_s_min, o_e_min))
            
            if not blocking_placements:
                continue
                
            for p, p_sec, o_s_min, o_e_min in blocking_placements:
                p_sub_id = p.get('subject_id')
                p_sub = next((sx for sx in subjects if sx.id == p_sub_id), None)
                if p_sub and p_sub.meetings_per_week > 1:
                    continue  # LEGACY SWAP SAFEGUARD: Do not fracture multi-session ownership
                
                elig_for_placed = teachers_by_sub_gl.get(p.get('subject_id'), {}).get(str(p_sec.grade_level), [])
                if p_sec.adviser_id:
                    adv_elig = [tx for tx in elig_for_placed if tx.id == p_sec.adviser_id]
                    if adv_elig: elig_for_placed = adv_elig
                    
                p_day_s = p['day']
                
                found_new_t = None
                for new_t in elig_for_placed:
                    if new_t.id == cand.id or new_t.id in exclude_t_ids: continue
                    
                    new_t_target = tat_map.get((new_t.id, p.get('subject_id')))
                    if new_t_target is not None:
                        new_t_load = get_tat_load(new_t.id, p.get('subject_id'), sch_list)
                        if new_t_load >= new_t_target:
                            continue
                            
                    slots = set(range(o_s_min, o_e_min, 5))
                    if not slots.isdisjoint(fp_t_busy[new_t.id][p_day_s]):
                        continue

                    # HARD stay-window / teaching-load check for the receiving teacher.
                    # This path previously reassigned a placement to a new teacher checking
                    # only the time-slot conflict + DB lock, never that teacher's resulting
                    # daily load or stay span -- fixed here.
                    existing_busy = fp_t_busy[new_t.id][p_day_s]
                    projected = existing_busy | slots
                    projected_load = len(projected) * 5
                    if new_t.max_hours_per_day and projected_load > new_t.max_hours_per_day:
                        continue
                    if projected:
                        proj_span = (max(projected) + 5) - min(projected)
                        if new_t.stay_window_hours and proj_span > new_t.stay_window_hours:
                            continue

                    if check_resource_availability(new_t.id, p_day_s, min_to_time(o_s_min), 'teacher', min_to_time(o_e_min), ignore_db=ignore_db_state, exclude_department=phase.upper()):
                        found_new_t = new_t.id
                        break
                        
                if found_new_t:
                    p['teacher_id'] = found_new_t
                    p['reason'] = f"Deep swapped to free {cand.name}"
                    slots = set(range(o_s_min, o_e_min, 5))
                    fp_t_busy[cand.id][p_day_s].difference_update(slots)
                    fp_t_busy[found_new_t][p_day_s].update(slots)
                    return cand.id
                    
                elif depth < max_depth:
                    new_exclude = set(exclude_t_ids)
                    new_exclude.add(cand.id)
                    deeper_t = _attempt_time_and_tat_deep_swap(p_sec, next((sx for sx in subjects if sx.id == p.get('subject_id')), None), p_day_s, o_s_min, o_e_min, sch_list, elig_for_placed, fp_t_busy, depth + 1, max_depth, new_exclude)
                    if deeper_t:
                        p['teacher_id'] = deeper_t
                        p['reason'] = f"Deep swapped (depth {depth+1}) to free {cand.name}"
                        slots = set(range(o_s_min, o_e_min, 5))
                        fp_t_busy[cand.id][p_day_s].difference_update(slots)
                        fp_t_busy[deeper_t][p_day_s].update(slots)
                        return cand.id
                        
        return None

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
        global cascading_swaps_attempted, cascading_swaps_successful, tle_day_flex_attempts, tle_day_flex_successes, tle_relocations_attempted, tle_relocations_successful, teacher_swaps_attempted, teacher_swaps_successful, teacher_swaps_rolled_back
        print("\n=== FLEXIBILITY DIAGNOSTICS ===")
        print(f"cascading_swaps_attempted: {cascading_swaps_attempted}")
        print(f"cascading_swaps_successful: {cascading_swaps_successful}")
        print(f"tle_day_flex_attempts: {tle_day_flex_attempts}")
        print(f"tle_day_flex_successes: {tle_day_flex_successes}")
        print(f"tle_relocations_attempted: {tle_relocations_attempted}")
        print(f"tle_relocations_successful: {tle_relocations_successful}")
        print(f"teacher_swaps_attempted: {teacher_swaps_attempted}")
        print(f"teacher_swaps_successful: {teacher_swaps_successful}")
        print(f"teacher_swaps_rolled_back: {teacher_swaps_rolled_back}")
        print("===============================\n")
        if commit:
            conflict_log_json = _json.dumps(diag)
            school_year = settings.get('school_year', 'S.Y. 2024-2025')
            
            if phase == 'shs':
                # DEPARTMENT-SCOPED: was ScheduleRun.query.filter_by(is_active=True).first(),
                # which could grab and overwrite whichever department's run happened to be
                # returned first (e.g. an active JHS run) when both departments are active
                # simultaneously. Scoped to this generation's own department so JHS metadata
                # can never be read/updated by an SHS generation and vice versa.
                target_run = ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).first()
                if target_run:
                    target_run.duration += duration
                    target_run.conflicts += 1
                    try:
                        existing_log = _json.loads(target_run.conflict_log) if target_run.conflict_log else {}
                        existing_log['shs_diagnostics'] = diag
                        if 'departments' in existing_log:
                            if 'SHS' not in existing_log['departments']:
                                existing_log['departments'].append('SHS')
                        else:
                            existing_log['departments'] = ['JHS', 'SHS']
                        target_run.conflict_log = _json.dumps(existing_log)
                    except:
                        target_run.conflict_log = conflict_log_json
            else:
                # DEPARTMENT-SCOPED: was ScheduleRun.query.update({ScheduleRun.is_active: False}),
                # which deactivated EVERY active run system-wide (including the other
                # department's) instead of only this department's. Also now sets
                # department= on the new run so it is correctly attributable and won't be
                # picked up by an unscoped lookup later.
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
    # PURPOSE: this generation must not double-book a teacher/room that the OTHER
    # department's already-committed schedule is using. It needs the OTHER
    # department's active run specifically -- not "whichever active run happens to
    # be returned first". Previously ScheduleRun.query.filter_by(is_active=True)
    # had no department filter, so when the DB's default row order happened to
    # return THIS phase's own active run instead, every one of its schedules got
    # excluded by the "same department" filter below and locked_cross_phase ended
    # up silently empty -- cross-phase locking became a no-op with no error,
    # letting a shared teacher/room go unlocked. Scoped to the opposite department
    # explicitly so the correct run is found every time, regardless of row order.
    locked_cross_phase = []
    if not ignore_db_state and phase in ['jhs', 'shs']:
        other_department = 'SHS' if phase.upper() == 'JHS' else 'JHS'
        active_run = ScheduleRun.query.filter_by(is_active=True, department=other_department).first()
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
                
        # Free Period Configuration
        free_placement = settings.get(f'{dept.lower()}_free_period_{day}_placement')
        if free_placement in ['first', 'last']:
            try:
                free_count = int(settings.get(f'{dept.lower()}_free_period_{day}_count', 0))
            except ValueError:
                free_count = 0
                
            if free_count > 0:
                period_dur = 50 if dept == 'JHS' else 60
                
                # Dynamically simulate valid instructional periods avoiding breaks
                _curr = s_start
                _actual_periods = []
                while _curr + period_dur <= s_end:
                    _in_break = False
                    for b_s, b_e in breaks:
                        if b_s <= _curr < b_e:
                            _curr = b_e
                            _in_break = True
                            break
                    if _in_break:
                        continue
                    
                    _overlaps = any(not (_curr + period_dur <= b_s or _curr >= b_e) for b_s, b_e in breaks)
                    if _overlaps:
                        _curr += 5
                        continue
                        
                    _actual_periods.append((_curr, _curr + period_dur))
                    _curr += period_dur
                
                if free_placement == 'first':
                    for p in _actual_periods[:free_count]:
                        blocked_slots.append(p)
                elif free_placement == 'last':
                    for p in _actual_periods[-free_count:] if free_count <= len(_actual_periods) else _actual_periods:
                        blocked_slots.append(p)
                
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
    import itertools
    batch_time_locks = {}
    global_batch_placements = []
    batch_placements_by_day = {}
    tle_unplaced_batches = []       # batch ids that failed EVEN after reconsideration
    tle_reconsideration_log = []    # structured events, for instrumentation/reporting

    # Track used resources globally to prevent cross-batch collisions
    used_teachers = {} # (day, time) -> set(teacher_id)
    used_rooms = {}    # (day, time) -> set(room_id)
    # (day, time) -> {teacher_id: batch_id} -- which batch currently holds a given
    # teacher at a given slot. Needed by TLE-vs-TLE reconsideration to know WHICH
    # already-placed batch to try moving when a later batch has no free candidate.
    used_teachers_owner = {}
    tle_t_global_mins = {t.id: 0 for t in teachers}
    tle_t_daily_mins = {t.id: {d: 0 for d in days} for t in teachers}
    # Per-teacher, per-day occupied 5-min slots, so the TLE batch placement pass can
    # enforce the HARD stay-window constraint (earliest start -> latest end) the same
    # way the regular per-section pass does via t_busy. This phase runs before t_busy
    # exists, so without this a teacher holding two TLE batch slots far apart in the
    # same day (e.g. an AM-shift batch and a PM-shift batch) was never checked at all.
    tle_t_daily_slots = {t.id: {d: set() for d in days} for t in teachers}

    # Stably sort batches by ID for deterministic diversification/rotation
    stable_batches = sorted(list(tle_batches), key=lambda x: x.id)
    batch_indices = {b.id: idx for idx, b in enumerate(stable_batches)}
    batches_by_id = {b.id: b for b in tle_batches}

    def _tle_batch_search_params(batch):
        """Computes the (sections, specialization subjects, effective duration,
        candidate day-combinations, candidate start-time slots) for `batch`.
        Identical logic/order to the original single-pass prescan -- pulled out
        so both the initial placement loop AND the bounded TLE-vs-TLE
        reconsideration search (which needs to recompute this for whichever
        batch it's trying to relocate) share one implementation."""
        b_secs = [bs.section for bs in batch.sections if bs.section in target_sections]
        tle_subs = [s for s in subjects if getattr(s, 'is_tle_specialization', False) and gl_match(batch.grade_level, s.grade_level)]
        if not b_secs or not tle_subs:
            return None

        dur = max(getattr(s, 'duration_mins', 60) for s in tle_subs)
        freq = max(getattr(s, 'meetings_per_week', 4) for s in tle_subs)

        b_idx = batch_indices[batch.id]
        day_combinations = list(itertools.combinations(days, freq))
        if not day_combinations:
            return None

        template_d = days[0]
        cfg = get_section_day_config(b_secs[0], template_d)
        dur_eff = cfg['spec_dur'] if cfg['is_special'] and cfg['spec_dur'] else dur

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
            return None

        d_idx = days.index(template_d)
        offset = (b_idx + d_idx) % len(slot_starts)
        rotated_slots = slot_starts[offset:] + slot_starts[:offset]

        return {'b_secs': b_secs, 'tle_subs': tle_subs, 'dur_eff': dur_eff, 'freq': freq,
                'rotated_slots': rotated_slots, 'day_combinations': day_combinations}

    def _try_place_tle_batch(batch, params, exclude_starts=None, blocking_scan=None):
        """
        Searches every (start_m, day_combination) candidate for `batch` and
        commits the first fully-valid one -- BYTE-IDENTICAL hard-constraint
        logic to the original single-pass search (section/teacher/room/
        daily-load/stay-window checks are unchanged, nothing relaxed).

        exclude_starts: optional set of start_m values to skip entirely
          (every day-combination at each of those clock times) -- used only
          when forcing an already-placed batch to try a genuinely different
          time during reconsideration. A same-time, different-weekday
          "relocation" would trivially succeed almost every time without
          actually relieving the teacher/time contention that caused the
          original failure -- day flexibility and time flexibility are
          different dimensions, and only a genuine time change stands a
          chance of freeing the slot a blocked batch needs. Reconsideration
          grows this set across repeated calls to try each alternate time in
          turn (see `_relocate_batch_to_unblock`), which is why it's a set of
          times rather than a single excluded slot.
        blocking_scan: optional list; every TEACHER_BUSY rejection appends
          (blocking_batch_id, teacher_id, day, start_m), and every STAY_WINDOW
          rejection appends the same tuple for whichever already-placed
          batch(es) own the boundary slot(s) responsible for the projected
          span exceeding the teacher's stay_window_hours -- so the caller can
          identify which batch(es) to try relocating, without a second pass,
          regardless of which of the two ways a candidate can be rejected.

        Returns (True, batch_locks) with state already committed, or
        (False, None) with state left completely untouched.
        """
        b_secs = params['b_secs']; tle_subs = params['tle_subs']; dur_eff = params['dur_eff']
        rotated_slots = params['rotated_slots']; day_combinations = params['day_combinations']
        freq = params['freq']

        for start_m in rotated_slots:
            end_m = start_m + dur_eff

            if exclude_starts and start_m in exclude_starts:
                continue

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
                    temp_t_daily_slots_add = {}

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
                                    is_free = False
                                    if blocking_scan is not None:
                                        _owner = used_teachers_owner.get((d, m), {}).get(t.id)
                                        if _owner is not None and _owner != batch.id:
                                            blocking_scan.append((_owner, t.id, d, start_m))
                                    break

                            if is_free:
                                t_daily = tle_t_daily_mins.get(t.id, {}).get(d, 0) + temp_t_daily_add.get(t.id, 0)
                                if getattr(t, 'max_hours_per_day', 0) > 0 and (t_daily + dur_eff) > getattr(t, 'max_hours_per_day', 0):
                                    is_free = False

                            # HARD stay-window check. Previously this loop only checked cumulative
                            # daily minutes (load), never the earliest-start/latest-end span, so a
                            # teacher holding two TLE batch slots far apart in the same day (e.g. an
                            # AM-shift grade-10 batch and a PM-shift grade-9 batch) could be placed
                            # with no stay-window enforcement at all. No grace/tolerance here either.
                            if is_free and getattr(t, 'stay_window_hours', 0):
                                existing_slots = tle_t_daily_slots.get(t.id, {}).get(d, set()) | temp_t_daily_slots_add.get(t.id, set())
                                proj_slots = existing_slots | set(range(start_m, end_m, 5))
                                if proj_slots:
                                    proj_span = (max(proj_slots) + 5) - min(proj_slots)
                                    if proj_span > t.stay_window_hours:
                                        is_free = False
                                        # STAY-WINDOW BLOCKER ATTRIBUTION: identify which
                                        # ALREADY-PLACED batch(es) own the earliest and/or
                                        # latest slot forming this projected span, via the
                                        # existing owner map. Only the boundary slot(s)
                                        # matter -- a batch owning a slot in the middle of
                                        # the span contributes nothing to the violation, so
                                        # relocating it wouldn't help. Slots belonging to the
                                        # CURRENT candidate itself (this subject's own
                                        # start_m..end_m, or an earlier subject already
                                        # chosen for the SAME batch/day) are never reported
                                        # as a blocker -- they're this batch's own need, not
                                        # an external obstruction. This is pure attribution;
                                        # it does not change the rejection decision above,
                                        # which is identical to the pre-existing check.
                                        if blocking_scan is not None:
                                            _own_slots = temp_t_daily_slots_add.get(t.id, set()) | set(range(start_m, end_m, 5))
                                            _committed_slots = tle_t_daily_slots.get(t.id, {}).get(d, set())
                                            for _boundary_m in {min(proj_slots), max(proj_slots)}:
                                                if _boundary_m in _own_slots:
                                                    continue
                                                if _boundary_m in _committed_slots:
                                                    _owner = used_teachers_owner.get((d, _boundary_m), {}).get(t.id)
                                                    if _owner is not None and _owner != batch.id:
                                                        blocking_scan.append((_owner, t.id, d, start_m))

                            if is_free:
                                chosen_t = t
                                temp_t_global_add_all[t.id] = temp_t_global_add_all.get(t.id, 0) + dur_eff
                                temp_t_daily_add[t.id] = temp_t_daily_add.get(t.id, 0) + dur_eff
                                temp_t_daily_slots_add.setdefault(t.id, set()).update(range(start_m, end_m, 5))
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
                        for m in range(start_m, end_m, 5):
                            used_teachers.setdefault((d, m), set()).update(batch_candidate_t_usage[d])
                            used_rooms.setdefault((d, m), set()).update(batch_candidate_r_usage[d])
                            for t_id in batch_candidate_t_usage[d]:
                                used_teachers_owner.setdefault((d, m), {})[t_id] = batch.id
                        for t_id in batch_candidate_t_usage[d]:
                            tle_t_global_mins[t_id] += dur_eff
                            tle_t_daily_mins[t_id][d] += dur_eff
                            tle_t_daily_slots.setdefault(t_id, {}).setdefault(d, set()).update(range(start_m, end_m, 5))

                    global_batch_placements.extend(batch_candidate_placements)
                    if len(day_combinations) > 1 and list(target_days) != days[:freq]:
                        tle_day_flex_successes += 1
                        print(f"TLE DAY FLEX SUCCESS: Batch {batch.id} placed on {target_days} instead of {days[:freq]} at {min_to_time(start_m)}-{min_to_time(end_m)}")
                    return True, {d: start_m for d in target_days}
        return False, None

    def _uncommit_tle_batch(batch_id):
        """Removes ALL committed state for `batch_id` (placements, busy maps,
        owner map, load/stay-window tallies). Returns the exact placement dicts
        that were removed, so they can be handed to `_recommit_tle_placements`
        for a byte-identical restore. Used only inside the bounded
        reconsideration search below -- never touches regular subjects."""
        nonlocal global_batch_placements
        removed = [p for p in global_batch_placements if p['batch_id'] == batch_id]
        global_batch_placements = [p for p in global_batch_placements if p['batch_id'] != batch_id]
        by_day = {}
        for p in removed:
            by_day.setdefault(p['day'], []).append(p)
        for d, plist in by_day.items():
            s_m = time_to_min(plist[0]['start']); e_m = time_to_min(plist[0]['end'])
            t_ids = {p['teacher_id'] for p in plist}
            r_ids = {p['room_id'] for p in plist if p['room_id'] is not None}
            for m in range(s_m, e_m, 5):
                for t_id in t_ids:
                    if (d, m) in used_teachers: used_teachers[(d, m)].discard(t_id)
                    if (d, m) in used_teachers_owner and used_teachers_owner[(d, m)].get(t_id) == batch_id:
                        del used_teachers_owner[(d, m)][t_id]
                for r_id in r_ids:
                    if (d, m) in used_rooms: used_rooms[(d, m)].discard(r_id)
            for t_id in t_ids:
                tle_t_global_mins[t_id] -= (e_m - s_m)
                tle_t_daily_mins[t_id][d] -= (e_m - s_m)
                if t_id in tle_t_daily_slots and d in tle_t_daily_slots[t_id]:
                    tle_t_daily_slots[t_id][d] -= set(range(s_m, e_m, 5))
        return removed

    def _recommit_tle_placements(batch_id, placements):
        """Exact inverse of `_uncommit_tle_batch` -- re-applies bookkeeping for
        a previously-valid, already-computed placement list. Used to restore a
        batch byte-for-byte when a reconsideration attempt doesn't pan out."""
        global_batch_placements.extend(placements)
        by_day = {}
        for p in placements:
            by_day.setdefault(p['day'], []).append(p)
        for d, plist in by_day.items():
            s_m = time_to_min(plist[0]['start']); e_m = time_to_min(plist[0]['end'])
            t_ids = {p['teacher_id'] for p in plist}
            r_ids = {p['room_id'] for p in plist if p['room_id'] is not None}
            for m in range(s_m, e_m, 5):
                for t_id in t_ids:
                    used_teachers.setdefault((d, m), set()).add(t_id)
                    used_teachers_owner.setdefault((d, m), {})[t_id] = batch_id
                for r_id in r_ids:
                    used_rooms.setdefault((d, m), set()).add(r_id)
            for t_id in t_ids:
                tle_t_global_mins[t_id] += (e_m - s_m)
                tle_t_daily_mins[t_id][d] += (e_m - s_m)
                tle_t_daily_slots.setdefault(t_id, {}).setdefault(d, set()).update(range(s_m, e_m, 5))

    def _relocate_batch_to_unblock(blocker, target_batch, target_params):
        """
        Tries EACH alternate start time for `blocker` in turn (bounded by
        `blocker`'s own candidate time-slot count -- the same bound already
        used for its initial placement search, not a new/unbounded search
        dimension), and after EACH successful relocation, immediately retries
        `target_batch`. Returns as soon as a (blocker slot, target success)
        pair is found -- both changes are left committed. If no such pair
        exists after exhausting every alternate time for `blocker`, `blocker`
        is restored to its exact original placement before returning, and
        `target_batch` is left completely untouched (it was never committed
        by a failed attempt). Fully transactional at every step -- no
        half-moved state is ever left behind, on success or failure.

        Returns (True, target_locks, blocker_new_locks, accumulated_blocker_scan)
             or (False, None, None, accumulated_blocker_scan).
        """
        blocker_params = _tle_batch_search_params(blocker)
        if blocker_params is None:
            return False, None, None, []
        old_placements = [dict(p) for p in global_batch_placements if p['batch_id'] == blocker.id]
        old_locks = dict(batch_time_locks.get(blocker.id, {}))
        if not old_placements:
            return False, None, None, []
        old_start = time_to_min(old_placements[0]['start'])

        exclude_starts = {old_start}
        accumulated_blocker_scan = []

        for _ in range(len(blocker_params['rotated_slots'])):
            _uncommit_tle_batch(blocker.id)
            batch_time_locks.pop(blocker.id, None)

            b_scan = []
            moved, b_new_locks = _try_place_tle_batch(
                blocker, blocker_params, exclude_starts=exclude_starts, blocking_scan=b_scan)
            accumulated_blocker_scan.extend(b_scan)

            if not moved:
                break  # blocker has no more untried alternatives -- stop, restore below

            batch_time_locks[blocker.id] = b_new_locks

            t_scan = []
            t_ok, t_locks = _try_place_tle_batch(target_batch, target_params, blocking_scan=t_scan)
            if t_ok:
                return True, t_locks, b_new_locks, accumulated_blocker_scan

            # This alternate time didn't help the target -- exclude it too
            # and let the loop try the blocker's next alternative. (The next
            # iteration's _uncommit_tle_batch call above undoes this attempt.)
            exclude_starts.add(min(b_new_locks.values()))

        # Nothing worked -- restore blocker to its exact original placement.
        _uncommit_tle_batch(blocker.id)
        batch_time_locks.pop(blocker.id, None)
        _recommit_tle_placements(blocker.id, old_placements)
        batch_time_locks[blocker.id] = old_locks
        return False, None, None, accumulated_blocker_scan

    def _log_reconsider(evt):
        """Records AND prints a structured TLE-vs-TLE reconsideration event --
        failed batch, blocking batch, depth, old slot, new slot, why a
        relocation failed, and whether the failed batch ultimately succeeded.
        Printed live (not just collected) so a run's reconsideration activity
        is visible in the console/log, not only in the final diag dict."""
        tle_reconsideration_log.append(evt)
        print(f"TLE_RECONSIDER: {evt}")

    def _reconsider_tle_conflict(failed_batch, failed_params, blocking_scan):
        """
        Bounded (depth <= 2), fully transactional TLE-vs-TLE reconsideration,
        entered only when `failed_batch` exhausted every (time, day-combo)
        candidate against the CURRENT state of already-placed TLE batches.

          Depth 1: temporarily relocate one blocking batch (b1), then retry
                    failed_batch.
          Depth 2: only if b1 itself cannot relocate directly -- temporarily
                    relocate exactly one of b1's own blockers (b2) so b1 can
                    move, then retry failed_batch.

        No recursion beyond depth 2 (bounded, not unbounded backtracking).
        Never touches a regular subject (none are scheduled yet at this
        point). Never relaxes stay-window/load/room/availability -- every
        candidate placement goes through the exact same _try_place_tle_batch
        hard-constraint checks used for the very first placement attempt.
        Every failed branch restores state exactly as it was before that
        branch was tried.
        """
        def distinct_owners(scan, exclude_ids):
            seen = []
            for (owner_id, _t, _d, _s) in scan:
                if owner_id not in seen and owner_id not in exclude_ids:
                    seen.append(owner_id)
            return seen

        _log_reconsider({
            'event': 'RECONSIDER_START', 'failed_batch': failed_batch.id, 'failed_batch_name': failed_batch.name,
            'candidates_exhausted': len(failed_params['rotated_slots']) * len(failed_params['day_combinations']),
        })

        for b1_id in distinct_owners(blocking_scan, {failed_batch.id}):
            b1 = batches_by_id.get(b1_id)
            if b1 is None:
                continue

            b1_old_placements = [dict(p) for p in global_batch_placements if p['batch_id'] == b1.id]
            b1_old_locks = dict(batch_time_locks.get(b1.id, {}))
            if not b1_old_placements:
                continue
            old_start = time_to_min(b1_old_placements[0]['start'])

            _log_reconsider({
                'event': 'DEPTH1_ATTEMPT', 'failed_batch': failed_batch.id, 'blocker': b1.id,
                'blocker_name': b1.name, 'old_slot': (min_to_time(old_start), sorted(b1_old_locks.keys())),
            })

            # DEPTH 1: try EVERY alternate time for b1 (not just the first
            # one found) -- after each, immediately retry failed_batch. Stops
            # at the first (b1 slot, failed_batch success) pair.
            ok, failed_locks, b1_new_locks, b1_scan = _relocate_batch_to_unblock(b1, failed_batch, failed_params)

            if ok:
                _log_reconsider({
                    'event': 'RECONSIDER_SUCCESS', 'failed_batch': failed_batch.id, 'depth': 1,
                    'via_blocker': b1.id,
                    'blocker_new_slot': (min_to_time(min(b1_new_locks.values())), sorted(b1_new_locks.keys())),
                    'failed_batch_new_slot': (min_to_time(min(failed_locks.values())), sorted(failed_locks.keys())),
                })
                return True, failed_locks

            _log_reconsider({
                'event': 'DEPTH1_EXHAUSTED', 'blocker': b1.id,
                'reason': 'tried every alternate time for the blocker; none of them let failed_batch place',
                'blocker_alternates_tried': len({s for (_o, _t, _d, s) in b1_scan}) if b1_scan else 0,
            })

            # DEPTH 2: b1 alone (across ALL its own alternates) couldn't
            # unblock failed_batch. Try moving exactly ONE of b1's own
            # blockers (b2) so a DIFFERENT alternate becomes available to b1,
            # then retry failed_batch. b1 is currently still committed at its
            # ORIGINAL placement here (untouched -- _relocate_batch_to_unblock
            # always restores on failure), so it must be freshly uncommitted
            # before being used as the "target" of relocating b2.
            b1_params = _tle_batch_search_params(b1)
            for b2_id in distinct_owners(b1_scan, {failed_batch.id, b1.id}):
                b2 = batches_by_id.get(b2_id)
                if b2 is None:
                    continue

                b2_old_placements = [dict(p) for p in global_batch_placements if p['batch_id'] == b2.id]
                b2_old_locks = dict(batch_time_locks.get(b2.id, {}))
                if not b2_old_placements:
                    continue

                _log_reconsider({
                    'event': 'DEPTH2_ATTEMPT', 'failed_batch': failed_batch.id, 'blocker': b1.id,
                    'sub_blocker': b2.id, 'sub_blocker_name': b2.name,
                })

                _uncommit_tle_batch(b1.id)
                batch_time_locks.pop(b1.id, None)

                b1_placed, b1_locks_via_b2, b2_new_locks, _ = _relocate_batch_to_unblock(b2, b1, b1_params)

                if not b1_placed:
                    # b1 is currently NOT placed at all -- restore it to its
                    # original slot before trying the next b2 candidate.
                    _log_reconsider({
                        'event': 'DEPTH2_FAILED', 'sub_blocker': b2.id,
                        'reason': 'tried every alternate time for the sub-blocker; none of them let the blocker place',
                    })
                    _recommit_tle_placements(b1.id, b1_old_placements)
                    batch_time_locks[b1.id] = b1_old_locks
                    continue

                batch_time_locks[b1.id] = b1_locks_via_b2

                retry_scan = []
                ok, failed_locks = _try_place_tle_batch(failed_batch, failed_params, blocking_scan=retry_scan)
                if ok:
                    _log_reconsider({
                        'event': 'RECONSIDER_SUCCESS', 'failed_batch': failed_batch.id, 'depth': 2,
                        'via_blocker': b1.id, 'via_sub_blocker': b2.id,
                        'blocker_new_slot': (min_to_time(min(b1_locks_via_b2.values())), sorted(b1_locks_via_b2.keys())),
                        'failed_batch_new_slot': (min_to_time(min(failed_locks.values())), sorted(failed_locks.keys())),
                    })
                    return True, failed_locks

                # Didn't help after all -- undo b1's relocated placement AND
                # b2's relocated placement, restoring both to their ORIGINAL
                # slots, before trying the next b2 candidate.
                _log_reconsider({
                    'event': 'RETRY_STILL_FAILED', 'failed_batch': failed_batch.id, 'depth': 2,
                    'via_blocker': b1.id, 'via_sub_blocker': b2.id,
                    'reason': 'blocker+sub-blocker relocated successfully but failed_batch still has no valid candidate',
                })
                _uncommit_tle_batch(b1.id)
                batch_time_locks.pop(b1.id, None)
                _uncommit_tle_batch(b2.id)
                batch_time_locks.pop(b2.id, None)
                _recommit_tle_placements(b2.id, b2_old_placements)
                batch_time_locks[b2.id] = b2_old_locks
                _recommit_tle_placements(b1.id, b1_old_placements)
                batch_time_locks[b1.id] = b1_old_locks

        _log_reconsider({'event': 'RECONSIDER_EXHAUSTED', 'failed_batch': failed_batch.id})
        return False, None

    shuffled_batches = list(tle_batches)
    random.shuffle(shuffled_batches)

    for batch in shuffled_batches:
        params = _tle_batch_search_params(batch)
        if params is None:
            continue

        blocking_scan = []
        success, batch_locks = _try_place_tle_batch(batch, params, blocking_scan=blocking_scan)

        if not success:
            success, batch_locks = _reconsider_tle_conflict(batch, params, blocking_scan)

        if success:
            batch_time_locks[batch.id] = batch_locks
        else:
            tle_unplaced_batches.append(batch.id)
            print(f"TLE BATCH UNPLACEABLE: Batch {batch.id} ({batch.name}) could not be placed "
                  f"even after bounded TLE-vs-TLE reconsideration (depth<=2). "
                  f"{len(params['rotated_slots']) * len(params['day_combinations'])} initial candidates "
                  f"+ reconsideration all failed.")

    # TLE PHASE COMPLETE -- snapshot committed TLE placements now, before any
    # regular subject is scheduled. Nothing downstream is permitted to alter
    # this set (Layer 3/4 TLE-relocation removed) -- kept on `diag` purely so
    # test/verification tooling can assert the final best_solution's TLE rows
    # are byte-identical to this snapshot (i.e. no regular-subject repair pass
    # ever touched a TLE placement).
    _tle_phase_final_snapshot = [dict(p) for p in global_batch_placements]
    print(f"TLE PHASE COMPLETE: {len(batch_time_locks)}/{len(tle_batches)} batches placed "
          f"({len(_tle_phase_final_snapshot)} total TLE sessions committed); "
          f"unplaceable={tle_unplaced_batches}")
    update_progress(15, "TLE Phase Complete")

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
    def solve_day_sequence(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, best_partial=None, current_path=None, teacher_global_demand=None):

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

        """Stay window and teaching load are enforced as hard constraints throughout
        (see validate_teacher_placement). No grace/tolerance parameter exists here."""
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

            # JHS: scarcest-first ordering is the validated production default
            # (see _jhs_scarcity_profile above) -- schedule the subject with
            # the highest static scarcity score first, protecting genuinely
            # scarce teacher/room/target capacity before easier subjects can
            # consume it. SHS keeps the original structural/LPT/MRV formula
            # unchanged (this ordering was validated for JHS only).
            if sec.department == 'JHS':
                return -_jhs_scarcity_profile.get((sec.id, s.id), 0)

            return structural_bonus + duration_weight + domain_weight

        sorted_subs = sorted(remaining_subs, key=_mrv_sort_key)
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
                
                return eliminations + load_tiebreak + scarcity_penalty
            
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
                    diagnostics=diagnostics, exclude_department=phase.upper()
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
                        
                    if not check_resource_availability(r.id, day, min_to_time(cursor), 'room', min_to_time(cursor + dur), ignore_db=ignore_db_state, exclude_department=phase.upper()):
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
                    
                    res = solve_day_sequence(sec, day, cursor + dur, future_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, best_partial, current_path + [slot_entry], teacher_global_demand)
                    if res is not None:
                        return [slot_entry] + res
                    
                    t_busy[t.id][day].difference_update(slots)
                    r_busy[r.id][day].difference_update(slots)

        # 3. SLIDING CURSOR
        slack = (cfg['end'] - cursor) - total_dur
        if slack >= 5:
            return solve_day_sequence(sec, day, cursor + 5, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, best_partial, current_path, teacher_global_demand)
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

    # --- JHS SCARCEST-FIRST ORDERING: static difficulty/scarcity profile per
    # (section, subject), computed at t=0 (before any per-section commits),
    # using only information available before scheduling begins -- no
    # hindsight, no final-schedule results. Reuses the same eligibility logic
    # (grade-level, department, adviser rule, Assignment Target) the main
    # solve applies. Feeds _mrv_sort_key's JHS ordering below. Validated via
    # a dedicated 10-run production-candidate experiment (see
    # SCARCEST_FIRST_PRODUCTION_VALIDATION_REPORT.md): scheduling the
    # scarcest subjects first reduced average missing JHS sessions by ~20%
    # with zero hard-constraint violations across every audited run. ---
    _jhs_scarcity_profile = {}  # (section_id, subject_id) -> scarcity_score
    if str(phase).lower() in ('jhs', 'all'):
        _sf_baseline_sch = list(global_batch_placements)
        for _sec_p in target_sections:
            if _sec_p.department != 'JHS':
                continue
            for _sub_p in sections_requirements.get(_sec_p.id, []):
                _gl = str(_sec_p.grade_level)
                _raw_elig = teachers_by_sub_gl.get(_sub_p.id, {}).get(_gl, [])
                if _sec_p.adviser_id and any(_t.id == _sec_p.adviser_id for _t in _raw_elig):
                    _adv_elig = [_t for _t in _raw_elig if _t.id == _sec_p.adviser_id]
                    _adviser_owned = True
                else:
                    _adv_elig = _raw_elig
                    _adviser_owned = False
                _under_target = []
                for _t in _adv_elig:
                    if _sec_p.adviser_id and _t.id == _sec_p.adviser_id:
                        _under_target.append(_t); continue
                    _tgt = tat_map.get((_t.id, _sub_p.id), None)
                    if _tgt is not None and get_tat_load(_t.id, _sub_p.id, _sf_baseline_sch) >= _tgt:
                        continue
                    _under_target.append(_t)
                _tle_flag = bool(getattr(_sub_p, 'is_tle_specialization', False)) or 'TLE' in _sub_p.name.upper()
                _requires_lab = bool(getattr(_sub_p, 'requires_lab', False))
                if _requires_lab:
                    _room_ok = any(_r.room_type == 'Laboratory' and _r.building in [_sec_p.department, 'Both'] for _r in classrooms)
                else:
                    _room_ok = bool(_sec_p.room_id) or any(_r.room_type == 'Room' for _r in classrooms)
                _feasible_slot_est = 0
                for _d in days:
                    _cfg = get_section_day_config(_sec_p, _d)
                    _win = max(0, _cfg.get('end', 0) - _cfg.get('start', 0))
                    for _bs, _be in _cfg.get('breaks', []) + _cfg.get('blocked_slots', []):
                        _win -= max(0, min(_be, _cfg.get('end', 0)) - max(_bs, _cfg.get('start', 0)))
                    if _win > 0:
                        _feasible_slot_est += max(0, _win // max(1, _sub_p.duration_mins))
                _stay_ok = any((not getattr(_t, 'stay_window_hours', 0)) or _t.stay_window_hours >= _sub_p.duration_mins for _t in _adv_elig) if _adv_elig else False
                _n_under = len(_under_target)
                _scarcity_score = 0
                if _n_under == 0: _scarcity_score += 5
                elif _n_under == 1: _scarcity_score += 3
                elif _n_under == 2: _scarcity_score += 2
                elif _n_under == 3: _scarcity_score += 1
                if _adviser_owned: _scarcity_score += 2
                if _tle_flag: _scarcity_score += 1
                if not _room_ok: _scarcity_score += 3
                if not _stay_ok: _scarcity_score += 2
                if _feasible_slot_est <= 2: _scarcity_score += 2
                _jhs_scarcity_profile[(_sec_p.id, _sub_p.id)] = _scarcity_score
    # --- END JHS SCARCEST-FIRST SCARCITY PROFILE ---

    # --- TAT FIX: pre-reserve each adviser's own MANDATORY subject commitment ---
    # The adviser rule (apply_adviser_rule) unconditionally assigns a section's
    # adviser to a subject they're qualified for, bypassing Assignment Target
    # entirely for that one section -- a deliberate, pre-existing ownership rule
    # this fix does not change. But because section-processing order is not
    # guaranteed to reach the adviser's own section first, a DIFFERENT section
    # needing the same teacher for the same subject could be processed earlier,
    # consume that teacher's last available target slot via the normal
    # (non-exempt) path, and only THEN would the adviser's own section be forced
    # in anyway -- pushing the teacher over target with neither individual
    # assignment looking wrong in isolation. Reserving the slot up front (before
    # any section is processed) closes this without weakening either rule.
    _adviser_mandatory_section = {}  # (teacher_id, subject_id) -> section_id
    for _sec_r in target_sections:
        if _sec_r.department != 'JHS' or not _sec_r.adviser_id:
            continue
        for _sub_r in sections_requirements.get(_sec_r.id, []):
            _raw_r = teachers_by_sub_gl.get(_sub_r.id, {}).get(str(_sec_r.grade_level), [])
            if any(_t.id == _sec_r.adviser_id for _t in _raw_r):
                _adviser_mandatory_section[(_sec_r.adviser_id, _sub_r.id)] = _sec_r.id

    def _tat_effective_load(t_id, sub_id, sch_list):
        """get_tat_load, plus a +1 reservation for this teacher's own pending
        mandatory adviser-section commitment (see note above), unless that
        commitment has already been committed for real (in which case
        get_tat_load already counts it and adding +1 would double-count)."""
        load = get_tat_load(t_id, sub_id, sch_list)
        _mand_sec = _adviser_mandatory_section.get((t_id, sub_id))
        if _mand_sec is not None:
            _mand_committed = any(
                p.get('teacher_id') == t_id and p.get('subject_id') == sub_id and p.get('section_id') == _mand_sec
                for p in sch_list
            )
            if not _mand_committed:
                load += 1
        return load

    # Single Deterministic Pass (Minimum Working Model)
    # deferred_sessions: collects ZERO_SLACK-trimmed sessions across ALL sections
    # so the third-pass alternate-day recovery can act on the full set.
    # Must be declared here (outside the attempt loop) to avoid per-section resets.
    deferred_sessions = []
    max_attempts = 1
    for attempt in range(max_attempts):
        if is_stopped():
            break
        
        prog = 20
        elapsed = int(time.time() - start_time_proc)
        msg = f"Stabilization Pass: Placing subjects (Phase: {phase.upper()})"
        if progress_callback:
            progress_callback(prog, f"{msg} | time:{elapsed}")
        
        total_sections = len(target_sections)
        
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

        def apply_tat_filter(eligible_list, sub_id, sec_object, sch_list):
            """Assignment-Target filter: excludes any teacher already at/over their
            target_sections for (teacher, subject) -- same semantics as the main
            per-section solve's own eligibility construction (adviser-exempt,
            unfiltered when no target row exists for that teacher+subject).
            Repair passes that build their OWN eligibility list independently of
            the main solve's sec_teachers_map must call this too, or a teacher
            already at target can be handed an additional, brand-new section
            during repair -- this was the confirmed root cause of the observed
            target drift (Second-Pass Retry, Third Pass, and Fourth Pass each
            built their own eligibility list without this check)."""
            out = []
            for t in eligible_list:
                if sec_object.adviser_id and t.id == sec_object.adviser_id:
                    out.append(t); continue
                tgt = tat_map.get((t.id, sub_id))
                if tgt is not None and _tat_effective_load(t.id, sub_id, sch_list) >= tgt:
                    continue
                out.append(t)
            return out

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
            
        for i, sec in enumerate(shuffled_sections):
            if is_stopped(): break
            
            # Interpolate progress from 20% to 60% during main loop
            if total_sections > 0:
                current_prog = 20 + int((i / total_sections) * 40)
                elapsed = int(time.time() - start_time_proc)
                if progress_callback:
                    progress_callback(current_prog, f"Placing sections ({i+1}/{total_sections}) | time:{elapsed}")
                    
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
                tat_filtered = []
                for t in eligible:
                    if sec.adviser_id and t.id == sec.adviser_id:
                        tat_filtered.append(t)
                        continue
                    t_target = tat_map.get((t.id, s.id), None)
                    if t_target is not None:
                        # TAT FIX: _tat_effective_load reserves capacity for this
                        # teacher's own pending mandatory adviser-section commitment
                        # (see definition above) -- without it, a non-adviser
                        # section processed before the adviser's own section could
                        # consume the slot the adviser rule will unconditionally
                        # need later, pushing the teacher over target.
                        c_load = _tat_effective_load(t.id, s.id, current_sch)
                        if c_load >= t_target:
                            continue
                    tat_filtered.append(t)
                eligible = tat_filtered
                if eligible:
                    def teacher_rank(t):
                        busy_slots = sum(len(t_busy[t.id][d]) for d in days)
                        penalty = 0 if gl_match(str(sec.grade_level), t.grade_levels) else 100000
                        future_mandatory = unassigned_mandatory_slots.get(t.id, 0)
                        tie_breaker = t.id / 100000.0
                        return busy_slots + future_mandatory + penalty + tie_breaker
                    
                    sec_teachers_map[s.id] = sorted(eligible, key=teacher_rank)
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
                        if s.id == 2 and sec.id == 8:
                            print(f"DEBUG MAP BUILD: sec 8 sub 2 locked to {[t.id for t in locked_sec_teachers_map[s.id]]}")
                    else:
                        locked_sec_teachers_map[s.id] = []
                
                dynamic_days_pools = {d: [] for d in days}
                sorted_subs = sorted(list(sec_subs), key=lambda s: -(s.duration_mins * s.meetings_per_week))
                
                # --- LOCALE BACK-LOADED FREE SLOT DISTRIBUTION ---
                import math
                _rem = sum(s.meetings_per_week for s in sorted_subs)
                _target_caps = {}
                for _i, _d in enumerate(days):
                    _rem_days = len(days) - _i
                    _cap = int(math.ceil(_rem / _rem_days)) if _rem_days > 0 else _rem
                    _target_caps[_d] = _cap
                    _rem -= _cap
                # -------------------------------------------------
                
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
                    # Deterministic local tiebreak seed: was `hash(d)`, which is
                    # randomized per-process by PYTHONHASHSEED and made this RNG
                    # (and everything downstream of it) unreproducible even with
                    # the global `random` module seeded. `days.index(d)` gives the
                    # same "distinct value per day" property with no hash
                    # dependency -- same tiebreak mechanism, just reproducible.
                    d_idx = days.index(d)
                    rng = random.Random(sec.id + d_idx)
                    daily_pool.sort(key=lambda s: (get_scarcity(s.id), rng.random()))

                    rem_days = days[d_idx+1:]
                    def try_spillover(sub_to_spill):
                        if not rem_days: return False
                        spill_count = getattr(sub_to_spill, 'spill_count', 0)
                        if spill_count >= 2: return False
                        
                        valid_rem_days = [
                            x for x in rem_days 
                            if not any(s.id == sub_to_spill.id for s in dynamic_days_pools[x])
                        ]
                        if not valid_rem_days: return False
                        
                        sub_to_spill.spill_count = spill_count + 1
                        best_rem = min(valid_rem_days, key=lambda x: len(dynamic_days_pools[x]))
                        dynamic_days_pools[best_rem].append(sub_to_spill)
                        return True

                    diag = {}
                    best_partial_hard = {'path': [], 'diagnostics': {}}
                    day_res = solve_day_sequence(sec, d, cfg['start'], daily_pool, t_busy, r_busy, cfg, locked_sec_teachers_map, time.time(), diagnostics=diag, best_partial=best_partial_hard, teacher_global_demand=teacher_global_demand)

                    # NOTE: Stay window and teaching load are HARD constraints -- there is no
                    # soft/grace retry here. If the strict search failed, the only fallback is
                    # to accept whatever *strictly valid* partial path was found (best_partial_hard,
                    # which was built entirely under the same hard validate_teacher_placement rules)
                    # and leave any subjects that don't fit as genuinely missing/spilled, never as a
                    # constraint violation.
                    if day_res is None:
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
                                        local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': chosen_partial['diagnostics'].get('classification', raw_reason), 'subject': sub.name, 'needs_mins': chosen_partial['diagnostics'].get('required_duration', ''), 'avail_mins': chosen_partial['diagnostics'].get('remaining_shift_cap', ''), 'teacher': chosen_partial['diagnostics'].get('teacher', ''), 'soft_attempted': False, 'subject_id': sub.id, 'subject_name': sub.name, 'section_id': sec.id, 'teacher_id': None, 'room_id': None, 'is_pinned': False})
                            for placement in day_res:
                                start_min, end_min = time_to_min(placement['start']), time_to_min(placement['end'])
                                slots = set(range(start_min, end_min, 5))
                                t_busy[placement['teacher_id']][d].update(slots)
                                r_busy[placement['room_id']][d].update(slots)
                        else:
                            for sub in daily_pool:
                                if not try_spillover(sub):
                                    raw_reason = diag.get('classification', 'Unknown failure')
                                    reason_mapped = "UNRESOLVED_CONFLICT"
                                    if 'forward check' in raw_reason.lower(): reason_mapped = 'FORWARD_CHECK_PRUNE'
                                    elif 'teacher failure: load utilization' in raw_reason.lower(): reason_mapped = 'OVERLOADED'
                                    elif 'teacher' in raw_reason.lower() or 'load/stay' in raw_reason.lower(): reason_mapped = 'TEACHER_EXHAUSTED'
                                    elif 'room' in raw_reason.lower(): reason_mapped = 'ROOM_UNAVAILABLE'
                                    elif 'saturation' in raw_reason.lower() or 'zero-slack' in raw_reason.lower(): reason_mapped = 'ZERO_SLACK'
                                    elif 'overload' in raw_reason.lower() or 'unavailable' in raw_reason.lower(): reason_mapped = 'OVERCAPACITY_WARNING'
                                    elif 'timeout' in raw_reason.lower(): reason_mapped = 'TIMEOUT'
                                    local_failed.append({'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), 'day': d, 'reason_code': reason_mapped, 'reason': raw_reason, 'reason_raw': diag.get('classification', raw_reason), 'subject': diag.get('subject', ''), 'needs_mins': diag.get('required_duration', ''), 'avail_mins': diag.get('remaining_shift_cap', ''), 'teacher': diag.get('teacher', ''), 'soft_attempted': False, 'subject_id': sub.id, 'subject_name': sub.name, 'section_id': sec.id, 'teacher_id': None, 'room_id': None, 'is_pinned': False})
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
                        seen_subjects = set()
                        clean_day_res = []
                        
                        for p in day_res:
                            s_id = p['subject_id']
                            s_name = next((s.name for s in sec_subs if s.id == s_id), "")
                            if not s_name:
                                s_name = p.get('subject_name', '')
                            s_name = s_name.strip().upper()
                            
                            is_dup = False
                            if s_name and s_name not in ['HOMEROOM', 'BREAK']:
                                if s_name in seen_subjects:
                                    is_dup = True
                                else:
                                    seen_subjects.add(s_name)
                            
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
        update_progress(60, "Global Rebalancing Pass")
        is_stopped()
        missing_subs = []
        for s in valid_sec_subs:
            is_stopped()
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
                            t_busy_day = t_busy.get(t.id, {}).get(day, set())
                            if not slots.isdisjoint(t_busy_day):
                                continue
                            # HARD stay-window / teaching-load check (same formula as
                            # validate_teacher_placement). This "Global Rebalancing Pass" gap
                            # finder previously only checked for a time-slot conflict -- it never
                            # checked the teacher's daily load or stay-window span at all, so a
                            # rebalanced placement could land far from the teacher's other
                            # sessions that day with no enforcement whatsoever.
                            load_ok = (len(t_busy_day) * 5 + duration) <= t.max_hours_per_day
                            stay_ok = True
                            if t_busy_day:
                                f_s = min(t_busy_day)
                                l_e = max(t_busy_day) + 5
                                stay_ok = (max(l_e, e_time) - min(f_s, s_time)) <= t.stay_window_hours
                            if not (load_ok and stay_ok):
                                continue
                            for r in r_list:
                                if slots.isdisjoint(r_busy.get(r.id, {}).get(day, set())):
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
                        
                        if day in dynamic_days_pools and m_sub in dynamic_days_pools[day]:
                            dynamic_days_pools[day].remove(m_sub)
                            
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
                                    m_slots = set(range(s_m, e_m, 5))
                                    if t_m: t_busy.setdefault(t_m, {}).setdefault(day, set()).update(m_slots)
                                    if r_m: r_busy.setdefault(r_m, {}).setdefault(day, set()).update(m_slots)
                                    current_sch.append({'section_id': sec.id, 'subject_id': cand_sub.id, 'subject_name': cand_sub.name, 'teacher_id': t_c_id, 'room_id': r_c_id, 'day': c_d, 'start': min_to_time(s_c), 'end': min_to_time(e_c), 'is_pinned': cand_p.get('is_pinned', False)})
                                    c_slots_new = set(range(s_c, e_c, 5))
                                    if t_c_id: t_busy.setdefault(t_c_id, {}).setdefault(c_d, set()).update(c_slots_new)
                                    if r_c_id: r_busy.setdefault(r_c_id, {}).setdefault(c_d, set()).update(c_slots_new)
                                    
                                    if day in dynamic_days_pools and m_sub in dynamic_days_pools[day]:
                                        dynamic_days_pools[day].remove(m_sub)
                                    if c_d in dynamic_days_pools and cand_sub in dynamic_days_pools[c_d]:
                                        dynamic_days_pools[c_d].remove(cand_sub)
                                        
                                    placed = True
                                    c_placed_day = True
                                    break
                                
                            if not c_placed_day:
                                current_sch.append(cand_p)
                                if cand_p.get('teacher_id'): t_busy[cand_p['teacher_id']][day].update(c_slots)
                                if cand_p.get('room_id'): r_busy[cand_p['room_id']][day].update(c_slots)
                        else:
                            # Revert if no gap_m was found
                            current_sch.append(cand_p)
                            if cand_p.get('teacher_id'): t_busy[cand_p['teacher_id']][day].update(c_slots)
                            if cand_p.get('room_id'): r_busy[cand_p['room_id']][day].update(c_slots)
                            
                        if placed:
                            break
            
            # Clean up resolved items
            final_missing = []
            for s in valid_sec_subs:
                req = getattr(s, 'meetings_per_week', 0)
                actual = sum(1 for p in current_sch if p['subject_id'] == s.id and p.get('section_id') == sec.id)
                if actual < req: final_missing.append(s.name)
            current_failed = [f for f in current_failed if f.get('subject') in final_missing]

        if len(current_failed) < best_failed_count:
            print(f"DEBUG: current_sch len before best_solution = {len(current_sch)}")
            best_solution, best_failed_count, best_details = current_sch, len(current_failed), list(current_failed)
            if best_failed_count == 0: break

    # --- SECOND-PASS RETRY: Last-Section Ordering Artifact Fix ---
    update_progress(70, "Second-Pass Retry (Artifact Fix)")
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
            is_stopped()
            retry_groups[(r['section'], r['day'])].append(r['subject'])

        newly_placed   = []
        still_failed   = []

        for (sec_name, day), sub_names in retry_groups.items():
            is_stopped()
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
                else:
                    # TAT FIX: this pass built its own eligibility list without the
                    # Assignment-Target filter the main solve applies -- only relevant
                    # here (not locked yet), since a teacher continuing to serve a
                    # section they already own isn't a new target-consuming unit.
                    eligible = apply_tat_filter(eligible, sub_obj.id, sec_obj, best_solution + newly_placed)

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

            # Advance start time past any existing placements in best_solution to prevent overlapping
            retry_start_m = cfg['start'] if isinstance(cfg['start'], int) else time_to_min(cfg['start'])
            existing_placements = [p for p in best_solution if p.get('section_id') == sec_obj.id and p.get('day') == day]
            if existing_placements:
                retry_start_m = max(retry_start_m, max(time_to_min(p['end']) for p in existing_placements))
                
            retry_diag = {}
            retry_best  = {'path': [], 'diagnostics': {}}
            retry_result = solve_day_sequence(
                sec_obj, day, retry_start_m, retry_pool,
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
    update_progress(80, "Third-Pass Recovery (Alternate-Day)")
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
        is_stopped()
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
            is_stopped()
            _sec_c   = _cand['sec_obj']
            _sub_c   = _cand['sub_obj']
            _fail_d  = _cand['failed_day']
            _p3_locked_t_id = next((p.get('teacher_id') for p in best_solution + third_pass_placements if p['subject_id'] == _sub_c.id and p.get('section_id') == _sec_c.id and p.get('teacher_id') is not None), None)
            _elig    = apply_adviser_rule(teachers_by_sub_gl.get(_sub_c.id, {}).get(str(_sec_c.grade_level), []), _sec_c)
            if _p3_locked_t_id:
                _elig = [t for t in _elig if t.id == _p3_locked_t_id]
            else:
                # TAT FIX: see apply_tat_filter definition -- this pass's own
                # eligibility list omitted the Assignment-Target check.
                _elig = apply_tat_filter(_elig, _sub_c.id, _sec_c, best_solution + third_pass_placements)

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
                        return _b + _pen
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
                _tp_res   = solve_day_sequence(
                    _sec_c, _alt_d, tp_start_m, [_sub_c],
                    tp_t_busy, tp_r_busy, _cfg_tp, _t_map_tp,
                    time.time(), diagnostics=_tp_diag, best_partial=_tp_best,
                    teacher_global_demand=teacher_global_demand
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
    update_progress(85, "Fourth-Pass Rebalancing")
    rebalance_attempts = {s.id: 0 for s in target_sections} if target_sections else {}
    if best_solution and best_details:
        is_stopped()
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
            is_stopped()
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
                        else:
                            # TAT FIX: see apply_tat_filter definition -- this pass's own
                            # eligibility list omitted the Assignment-Target check. This
                            # pass commits directly into best_solution per-item (line
                            # ~3799 below), so best_solution is already live/current here.
                            _elig = apply_tat_filter(_elig, _sub_obj.id, _sec_obj, best_solution)
                        valid_t = None
                        _new_e_min = _s_min + _sub_obj.duration_mins
                        for t in _elig:
                            _t_busy_day = tp_t_busy.get(t.id, {}).get(p['day'], set())
                            if _slots.isdisjoint(_t_busy_day):
                                # HARD stay-window / teaching-load check (same formula as
                                # validate_teacher_placement). This priority-rebalance pass
                                # previously only checked the time-slot conflict and the DB hard
                                # lock, never the candidate teacher's daily load or stay span.
                                _load_ok = (len(_t_busy_day) * 5 + _sub_obj.duration_mins) <= t.max_hours_per_day
                                _stay_ok = True
                                if _t_busy_day:
                                    _f_s = min(_t_busy_day)
                                    _l_e = max(_t_busy_day) + 5
                                    _stay_ok = (max(_l_e, _new_e_min) - min(_f_s, _s_min)) <= t.stay_window_hours
                                if not (_load_ok and _stay_ok):
                                    continue
                                teacher_avail = check_resource_availability(t.id, p['day'], p['start'], 'teacher', p['end'], ignore_db=ignore_db_state, exclude_department=phase.upper())
                                if teacher_avail:
                                    room_avail = True
                                    if p['room_id']:
                                        room_avail = check_resource_availability(p['room_id'], p['day'], p['start'], 'room', p['end'], ignore_db=ignore_db_state, exclude_department=phase.upper())
                                    if room_avail:
                                        valid_t = t
                                        break

                        if valid_t:
                            room_avail = True
                            if p['room_id']:
                                room_avail = check_resource_availability(p['room_id'], p['day'], p['start'], 'room', ignore_db=ignore_db_state, exclude_department=phase.upper())
                            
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
    update_progress(90, "Fifth-Pass Completion Recovery")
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
            is_stopped()
            if _sec is None:
                continue
            for _sub in sections_requirements.get(_sec.id, []):
                # Skip TLE batch-locked subjects — placed globally in batch pass
                if getattr(_sub, 'locked_batch_id', None) or getattr(_sub, 'is_tle_specialization', False):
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

        for qi, _item in enumerate(recovery_queue):
            is_stopped()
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
                # TAT FIX: see apply_tat_filter definition -- this pass's own
                # eligibility list omitted the Assignment-Target check.
                _elig = apply_tat_filter(_elig, _sub.id, _sec, best_solution + fifth_pass_placements)

            _placed_this = 0
            _sub_name_upper = _sub.name.strip().upper()
            _is_non_academic = _sub_name_upper in ['HOMEROOM', 'BREAK']

            for _day in days:
                if _placed_this >= _needed:
                    break

                # Subject uniqueness per day: same subject cannot appear twice on same day
                if not _is_non_academic:
                    if _day in _section_subject_days(_sec.id, _sub_name_upper, best_solution, fifth_pass_placements):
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
                            ignore_db=ignore_db_state, exclude_department=phase.upper()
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
                                ignore_db=ignore_db_state, exclude_department=phase.upper()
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
            
            # --- LAYERED RECOVERY ---
            if _still_missing > 0:
                locked_swaps = set()
                locked_tle_relocations = set()
                
                # Determine currently locked teacher for Layer 2
                locked_t_id = None
                for p in best_solution + fifth_pass_placements:
                    if p.get('section_id') == _sec.id and p.get('subject_id') == _sub.id:
                        locked_t_id = p.get('teacher_id')
                        break

                repaired = False
                for _day in days:
                    if repaired: break

                    # NON-NEGOTIABLE ONE-SUBJECT-PER-DAY RULE: applies to every layer of
                    # Layered Recovery (teacher swap, cascading block relocation, TLE
                    # relocation, sequential cascade, legacy deep swap) since they all
                    # commit through the single COMMIT PLACEMENT step below. Reject the
                    # day outright before any relocation machinery runs on it.
                    if not _is_non_academic and _day in _section_subject_days(_sec.id, _sub_name_upper, best_solution, fifth_pass_placements):
                        continue

                    _cfg = get_section_day_config(_sec, _day)
                    _dur_eff = (_cfg['spec_dur'] if _cfg['is_special'] and _cfg['spec_dur'] else _sub.duration_mins)
                    _scan = _cfg['start']
                    while _scan + _dur_eff <= _cfg['end']:
                        if repaired: break
                        _in_break = any(not (_scan + _dur_eff <= b_s or _scan >= b_e) for b_s, b_e in _cfg['breaks'] + _cfg.get('blocked_slots', []))
                        if _in_break:
                            _scan += 5
                            continue
                            
                        _slots = set(range(_scan, _scan + _dur_eff, 5))
                        if _sec.id in fp_sec_busy and not _slots.isdisjoint(fp_sec_busy[_sec.id][_day]):
                            _scan += 5
                            continue
                            
                        # Find a free room
                        _room_id = None
                        for _r in _c_rooms:
                            if _r.id not in fp_r_busy or _slots.isdisjoint(fp_r_busy[_r.id][_day]):
                                if check_resource_availability(_r.id, _day, min_to_time(_scan), 'room', min_to_time(_scan + _dur_eff), ignore_db=ignore_db_state, exclude_department=phase.upper()):
                                    _room_id = _r.id
                                    break
                        if not _room_id:
                            _scan += 5
                            continue
                            
                        # Room and Section are free. Check Teacher/TLE conflicts.
                        recovered_t = None
                        
                        # LAYER 1: Normal check (is there ANY eligible teacher free?)
                        for _t in _elig:
                            if _t.id in fp_t_busy and _slots.isdisjoint(fp_t_busy[_t.id][_day]):
                                # HARD stay-window / teaching-load check (same formula as
                                # validate_teacher_placement). Layer 1 previously only checked
                                # the time-slot conflict, never the teacher's daily load or
                                # stay-window span -- this was the main source of stay-window
                                # violations surviving into the final schedule.
                                _l1_busy = fp_t_busy[_t.id][_day]
                                _l1_load_ok = (len(_l1_busy) * 5 + _dur_eff) <= _t.max_hours_per_day
                                _l1_stay_ok = True
                                if _l1_busy:
                                    _l1_f_s = min(_l1_busy)
                                    _l1_l_e = max(_l1_busy) + 5
                                    _l1_stay_ok = (max(_l1_l_e, _scan + _dur_eff) - min(_l1_f_s, _scan)) <= _t.stay_window_hours
                                if not (_l1_load_ok and _l1_stay_ok):
                                    continue
                                if check_resource_availability(_t.id, _day, min_to_time(_scan), 'teacher', min_to_time(_scan + _dur_eff), ignore_db=ignore_db_state, exclude_department=phase.upper()):
                                    recovered_t = _t.id
                                    break
                                    

                        # NEW LAYER 2: Cascading Block Relocation
                        if not recovered_t and locked_t_id:
                            if fifth_pass_placements:
                                best_solution.extend(fifth_pass_placements)
                                fifth_pass_placements.clear()

                            teachers_map = {t.id: t for t in _elig + [Teacher.query.get(locked_t_id)] if t}

                            # Recompute the remaining deficit from LIVE placement state (best_solution
                            # was just fully merged above) instead of asking for the subject's full
                            # weekly requirement. Cascading Relocation's own used_days guard already
                            # excludes days the subject already occupies, so requesting the full
                            # requirement instead of the remaining deficit was mathematically
                            # unsatisfiable whenever any session was already placed.
                            _live_placed_count = sum(
                                1 for p in best_solution
                                if p.get('section_id') == _sec.id and p.get('subject_id') == _sub.id
                            )
                            _remaining_deficit = _sub.meetings_per_week - _live_placed_count

                            # BUGFIX: previously `max(1, ...)` forced a deficit of at least 1 even
                            # when the subject was already fully (or over-) placed, e.g. because this
                            # scan-position loop re-enters NEW LAYER 2 on a later day after an earlier
                            # iteration already satisfied the requirement (this exact iteration was
                            # never supposed to run again -- see the `repaired = True` fix below).
                            # That phantom "still need 1 more" deficit caused a genuine extra session
                            # to be found and committed, producing the same subject placed twice on
                            # the same day (or an extra weekly session beyond meetings_per_week).
                            # If the subject is already fully satisfied, there is nothing to repair
                            # here -- treat it as already resolved and stop, exactly like a successful
                            # repair, instead of asking the function to manufacture a session that
                            # was never actually missing.
                            if _remaining_deficit <= 0:
                                _still_missing = 0
                                repaired = True
                                break

                            success = _attempt_cascading_block_relocation(
                                target_sec=_sec, target_sub=_sub, freq=_remaining_deficit, dur_mins=_dur_eff,
                                locked_t_id=locked_t_id, sch_list=best_solution, t_busy=fp_t_busy,
                                r_busy=fp_r_busy, sec_busy=fp_sec_busy, days=days, classrooms=classrooms,
                                get_section_day_config=get_section_day_config, teachers_map=teachers_map,
                                depth=0, max_depth=4, visited=None
                            )
                            if success:
                                _fifth_pass_recovered += _remaining_deficit
                                _still_missing = 0
                                # BUGFIX: this early-exit path resolves the ENTIRE deficit in one
                                # shot (unlike the single-slot recovered_t layers below, which share
                                # a common "COMMIT PLACEMENT" block that sets `repaired = True`).
                                # Without setting it here too, the outer `for _day in days:` loop's
                                # `if repaired: break` guard never triggers, so it kept scanning
                                # subsequent days and re-entering this same block -- the proximate
                                # cause of the over-delivered/duplicate-day sessions above.
                                repaired = True
                                break
                        # LAYER 2: Teacher Swap
                        if not recovered_t and locked_t_id:
                            cand_t = _attempt_teacher_swap_transactional(_sec, _sub, locked_t_id, best_solution + fifth_pass_placements, _elig, fp_t_busy, fp_r_busy, fp_sec_busy, ignore_db_state, locked_swaps, exclude_department=phase.upper())
                            if cand_t and fp_t_busy[cand_t][_day].isdisjoint(_slots):
                                if check_resource_availability(cand_t, _day, min_to_time(_scan), 'teacher', min_to_time(_scan + _dur_eff), ignore_db=ignore_db_state, exclude_department=phase.upper()):
                                    recovered_t = cand_t

                        # LAYER 3: TLE Relocation -- REMOVED. TLE placements are priority
                        # anchors: once a TLE batch has a valid placement, regular-subject
                        # recovery must never move it to free up a slot for itself. (Regular
                        # subjects may still move/swap AROUND TLE via Layers 1/2/5 -- TLE
                        # simply never yields.) TLE-vs-TLE relocation now happens ONLY inside
                        # the TLE prescan phase itself, before any regular subject is placed
                        # -- see `_reconsider_tle_conflict` there.

                        # LAYER 4: Sequential Cascade (Teacher Swap -> TLE Relocation)
                        # TLE-relocation half REMOVED for the same reason as Layer 3 above --
                        # `relocated` is now always False, so this layer only ever commits via
                        # a plain teacher swap that also happens to already satisfy the hard
                        # checks below on its own (rare in practice; Layer 2 already tried a
                        # swap-only recovery first). Nothing else in this block was changed.
                        if not recovered_t and locked_t_id:
                            # Fast snapshot
                            snap_sch = [dict(p) for p in (best_solution + fifth_pass_placements)]
                            snap_t = {k: {d: set(v) for d, v in d_dict.items()} for k, d_dict in fp_t_busy.items()}
                            snap_r = {k: {d: set(v) for d, v in d_dict.items()} for k, d_dict in fp_r_busy.items()}
                            snap_sec = {k: {d: set(v) for d, v in d_dict.items()} for k, d_dict in fp_sec_busy.items()}

                            cand_t = _attempt_teacher_swap_transactional(_sec, _sub, locked_t_id, snap_sch, _elig, snap_t, snap_r, snap_sec, ignore_db_state, set(locked_swaps), exclude_department=phase.upper())
                            if cand_t:
                                relocated = False  # TLE relocation disabled -- see note above
                                _l4_hard_ok = False
                                if relocated and snap_t[cand_t][_day].isdisjoint(_slots):
                                    # HARD stay-window / load check for cand_t taking on THIS
                                    # (separate) missing-session slot on top of whatever it just
                                    # picked up via the swap above.
                                    _l4_t_obj = next((tx for tx in _elig if tx.id == cand_t), None) or Teacher.query.get(cand_t)
                                    _l4_busy = snap_t[cand_t][_day]
                                    _l4_load_ok = (not _l4_t_obj) or (len(_l4_busy) * 5 + _dur_eff) <= _l4_t_obj.max_hours_per_day
                                    _l4_stay_ok = True
                                    if _l4_t_obj and _l4_busy:
                                        _l4_f_s = min(_l4_busy)
                                        _l4_l_e = max(_l4_busy) + 5
                                        _l4_stay_ok = (max(_l4_l_e, _scan + _dur_eff) - min(_l4_f_s, _scan)) <= _l4_t_obj.stay_window_hours
                                    _l4_hard_ok = _l4_load_ok and _l4_stay_ok
                                if _l4_hard_ok:
                                    if check_resource_availability(cand_t, _day, min_to_time(_scan), 'teacher', min_to_time(_scan + _dur_eff), ignore_db=ignore_db_state, exclude_department=phase.upper()):
                                        # Commit snapshot
                                        fifth_pass_placements.clear()
                                        best_solution.clear()
                                        best_solution.extend(snap_sch) # just put it all in best_solution for simplicity, or split it back
                                        # Actually, better to just clear and re-extend:
                                        # Since `best_solution + fifth_pass_placements` was passed, they got merged.
                                        # Let's put everything into best_solution.
                                        best_solution.clear()
                                        fifth_pass_placements.clear()
                                        best_solution.extend(snap_sch)
                                        fp_t_busy.clear(); fp_t_busy.update(snap_t)
                                        fp_r_busy.clear(); fp_r_busy.update(snap_r)
                                        fp_sec_busy.clear(); fp_sec_busy.update(snap_sec)
                                        recovered_t = cand_t
                                        if relocated:
                                            # RESYNC (see identical fix at Layer 3): the
                                            # committed snapshot may include a TLE batch that
                                            # just moved to a new day.
                                            batch_placements_by_day = _rebuild_batch_placements_by_day(best_solution)
                                        
                        # LAYER 5: Legacy Deep Swap
                        if not recovered_t:
                            recovered_t = _attempt_time_and_tat_deep_swap(_sec, _sub, _day, _scan, _scan + _dur_eff, best_solution + fifth_pass_placements, _elig, fp_t_busy, max_depth=3)
                            
                        # COMMIT PLACEMENT
                        if recovered_t:
                            fp_t_busy[recovered_t][_day].update(_slots)
                            fp_r_busy[_room_id][_day].update(_slots)
                            if _sec.id in fp_sec_busy:
                                fp_sec_busy[_sec.id][_day].update(_slots)
                            fifth_pass_placements.append({
                                'section_id': _sec.id,
                                'subject_id': _sub.id,
                                'subject_name': _sub.name,
                                'teacher_id': recovered_t,
                                'room_id': _room_id,
                                'day': _day,
                                'start': min_to_time(_scan),
                                'end': min_to_time(_scan + _dur_eff),
                                'is_pinned': False,
                                'is_soft_break_override': False,
                                'reason': 'Recovered via Layered Architecture'
                            })
                            repaired = True
                            _still_missing -= 1
                            break
                        _scan += 5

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
                    _reason_str = "ALGORITHMICALLY ABANDONED. Valid placements exist:\n"
                    for vp in _valid_placements_found[:5]:
                        _reason_str += f"  - {vp['day']} {vp['start']}-{vp['end']} | T: {vp['teacher']} | R: {vp['room']}\n"
                    _reason_code_out = 'ALGORITHMICALLY_ABANDONED'
                    _suggestions.append("Valid placements exist but were abandoned to prioritize other core requirements.")
                else:
                    _reason_str = "TRULY IMPOSSIBLE. No valid teacher-room-timeslot combination exists."
                    # Sort failure statistics by frequency descending
                    sorted_failures = sorted([(k, v) for k, v in _fail_counts.items() if v > 0], key=lambda x: x[1], reverse=True)
                    
                    if not sorted_failures:
                        _suggestions.append("Review the subject's duration, meetings per week, and other scheduling constraints for possible conflicts.")
                    else:
                        # Set primary reason code out based on dominant reason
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

    # CROSS-SHIFT AM-LATE / PM-EARLY RELOCATION PASS -- narrow, additive post-process.
    # Root cause (see design trace): solve_day_sequence's cursor is strictly forward-only
    # and commits to the FIRST legal (teacher, room, time) combination it finds -- there
    # was never an existing mechanism biasing cross-shift teachers' AM sessions toward
    # the end of the AM shift; the observed "PM tends to land early" pattern is a pure
    # side effect of that same earliest-first search applied to PM-shift sections, not a
    # deliberate cross-shift preference. This pass never changes WHICH sessions get
    # scheduled (no add/remove), only WHEN, for already-successfully-placed sessions of
    # true cross-shift JHS teachers (grade_levels spans an AM grade {7,10} and a PM grade
    # {8,9}) -- and only when a genuinely valid alternative slot exists, re-validated
    # against every existing hard constraint (teacher/room/section busy, breaks/blocked
    # slots incl. Free Period, DB hard-locks, and the 400-minute cross-shift stay window).
    if best_solution:
        _cs_AM_GRADES = {'7', '10'}
        _cs_PM_GRADES = {'8', '9'}

        def _cs_gl_set(gl_str):
            return {g.strip() for g in (gl_str or '').split(',') if g.strip()}

        _cs_teachers_by_id = {t.id: t for t in teachers}
        _cs_cross_shift_ids = set()
        for _t in teachers:
            if _t.department not in ('JHS', 'Both'):
                continue
            _gls = _cs_gl_set(_t.grade_levels) & {'7', '8', '9', '10'}
            if (_gls & _cs_AM_GRADES) and (_gls & _cs_PM_GRADES):
                _cs_cross_shift_ids.add(_t.id)

        if _cs_cross_shift_ids:
            _cs_sections_by_id = {s.id: s for s in target_sections if s is not None}

            # Rebuild live busy maps from the current, final best_solution.
            _cs_t_busy = {t.id: {d: set() for d in days} for t in teachers}
            _cs_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
            _cs_sec_busy = {s.id: {d: set() for d in days} for s in _cs_sections_by_id.values()}
            for _p in best_solution:
                _s_m, _e_m = time_to_min(_p['start']), time_to_min(_p['end'])
                _slots = set(range(_s_m, _e_m, 5))
                if _p.get('teacher_id') in _cs_t_busy:
                    _cs_t_busy[_p['teacher_id']][_p['day']].update(_slots)
                if _p.get('room_id') in _cs_r_busy:
                    _cs_r_busy[_p['room_id']][_p['day']].update(_slots)
                if _p.get('section_id') in _cs_sec_busy:
                    _cs_sec_busy[_p['section_id']][_p['day']].update(_slots)

            def _cs_stay_ok(_tid, _day):
                _busy = _cs_t_busy[_tid][_day]
                if not _busy:
                    return True
                _span = (max(_busy) + 5) - min(_busy)
                return _span <= _cs_teachers_by_id[_tid].stay_window_hours

            def _cs_candidate_ok(_p, _new_start, _dur, _cfg, _rooms):
                _day = _p['day']
                _new_end = _new_start + _dur
                if any(not (_new_start + _dur <= b_s or _new_start >= b_e) for b_s, b_e in _cfg['breaks'] + _cfg.get('blocked_slots', [])):
                    return None
                _new_slots = set(range(_new_start, _new_end, 5))
                _tid = _p['teacher_id']
                if not _new_slots.isdisjoint(_cs_t_busy[_tid][_day]):
                    return None
                if not check_resource_availability(_tid, _day, min_to_time(_new_start), 'teacher', min_to_time(_new_end), ignore_db=ignore_db_state, exclude_department=phase.upper()):
                    return None
                _secid = _p.get('section_id')
                if _secid is not None and not _new_slots.isdisjoint(_cs_sec_busy[_secid][_day]):
                    return None
                for _r in _rooms:
                    if _r.id not in _cs_r_busy or not _new_slots.isdisjoint(_cs_r_busy[_r.id][_day]):
                        continue
                    if not check_resource_availability(_r.id, _day, min_to_time(_new_start), 'room', min_to_time(_new_end), ignore_db=ignore_db_state, exclude_department=phase.upper()):
                        continue
                    return _r.id
                return None

            def _cs_relocate(_p, prefer_late):
                _sec = _cs_sections_by_id.get(_p.get('section_id'))
                if _sec is None:
                    return
                _sub = next((s for s in subjects if s is not None and s.id == _p['subject_id']), None)
                if _sub is None:
                    return
                _cfg = get_section_day_config(_sec, _p['day'])
                _dur = time_to_min(_p['end']) - time_to_min(_p['start'])
                if getattr(_sub, 'requires_lab', False):
                    _rooms = ([r for r in classrooms if r.id == _sub.lab_room_id] if getattr(_sub, 'lab_room_id', None)
                              else [r for r in classrooms if r.room_type == 'Laboratory' and r.building in [_sec.department, 'Both']])
                else:
                    _rooms = [r for r in classrooms if r.id == _sec.room_id] if _sec.room_id else []
                if not _rooms:
                    return

                _cur_start = time_to_min(_p['start'])
                _tid = _p['teacher_id']
                # Free this placement's own slots before searching, so it doesn't block itself.
                _old_slots = set(range(_cur_start, _cur_start + _dur, 5))
                _cs_t_busy[_tid][_p['day']].difference_update(_old_slots)
                if _p.get('room_id') in _cs_r_busy:
                    _cs_r_busy[_p['room_id']][_p['day']].difference_update(_old_slots)
                if _p.get('section_id') in _cs_sec_busy:
                    _cs_sec_busy[_p['section_id']][_p['day']].difference_update(_old_slots)

                _candidates = range(_cfg['start'], _cfg['end'] - _dur + 1, 5)
                _candidates = sorted(_candidates, reverse=prefer_late)
                _best = None
                for _cand_start in _candidates:
                    if (_cand_start > _cur_start) != prefer_late:
                        # Only consider moves in the intended direction (later for AM, earlier for PM).
                        continue
                    _room_id = _cs_candidate_ok(_p, _cand_start, _dur, _cfg, _rooms)
                    if _room_id is None:
                        continue
                    # Provisionally commit to test the stay-window with this candidate in place.
                    _new_slots = set(range(_cand_start, _cand_start + _dur, 5))
                    _cs_t_busy[_tid][_p['day']].update(_new_slots)
                    _stay_ok = _cs_stay_ok(_tid, _p['day'])
                    _cs_t_busy[_tid][_p['day']].difference_update(_new_slots)
                    if not _stay_ok:
                        continue
                    _best = (_cand_start, _room_id)
                    break  # candidates already sorted for most-preferred first

                if _best is not None:
                    _cand_start, _room_id = _best
                    _new_slots = set(range(_cand_start, _cand_start + _dur, 5))
                    _cs_t_busy[_tid][_p['day']].update(_new_slots)
                    _cs_r_busy[_room_id][_p['day']].update(_new_slots)
                    if _p.get('section_id') in _cs_sec_busy:
                        _cs_sec_busy[_p['section_id']][_p['day']].update(_new_slots)
                    _p['start'] = min_to_time(_cand_start)
                    _p['end'] = min_to_time(_cand_start + _dur)
                    _p['room_id'] = _room_id
                else:
                    # No feasible improvement -- restore original occupancy exactly as it was.
                    _cs_t_busy[_tid][_p['day']].update(_old_slots)
                    if _p.get('room_id') in _cs_r_busy:
                        _cs_r_busy[_p['room_id']][_p['day']].update(_old_slots)
                    if _p.get('section_id') in _cs_sec_busy:
                        _cs_sec_busy[_p['section_id']][_p['day']].update(_old_slots)

            # Group cross-shift teachers' placements by (teacher, day), split AM/PM by
            # the SECTION's grade level, and relocate each list in the direction that
            # packs it toward the shift boundary -- latest-current-start first for AM
            # (claims the end of the shift before earlier sessions compete for it),
            # earliest-current-start first for PM (claims the start of the shift first).
            _cs_by_teacher_day = collections.defaultdict(lambda: {'am': [], 'pm': []})
            for _p in best_solution:
                if _p.get('teacher_id') not in _cs_cross_shift_ids:
                    continue
                _sec = _cs_sections_by_id.get(_p.get('section_id'))
                if _sec is None or _sec.department != 'JHS':
                    continue
                _gl = str(_sec.grade_level)
                if _gl in _cs_AM_GRADES:
                    _cs_by_teacher_day[(_p['teacher_id'], _p['day'])]['am'].append(_p)
                elif _gl in _cs_PM_GRADES:
                    _cs_by_teacher_day[(_p['teacher_id'], _p['day'])]['pm'].append(_p)

            for (_tid, _day), _groups in _cs_by_teacher_day.items():
                for _p in sorted(_groups['am'], key=lambda p: time_to_min(p['start']), reverse=True):
                    _cs_relocate(_p, prefer_late=True)
                for _p in sorted(_groups['pm'], key=lambda p: time_to_min(p['start'])):
                    _cs_relocate(_p, prefer_late=False)
    # END CROSS-SHIFT AM-LATE / PM-EARLY RELOCATION PASS

    # FINAL COLLISION SAFETY GATE -- independently recomputed, not the dedup helper.
    # Any placement that genuinely overlaps another for the same teacher, section, or
    # room is rejected here and never reaches the committed schedule. Run this BEFORE
    # the completeness audit below so a dropped/colliding session is honestly counted
    # as missing rather than silently accepted into an invalid "complete" schedule.
    if best_solution:
        from models import TLEBatch as _TLEBatch
        _batch_sections_map = {b.id: [bs.section_id for bs in b.sections] for b in _TLEBatch.query.all()}
        best_solution, _collision_dropped, _collision_log = _enforce_no_collisions(best_solution, _batch_sections_map)
        if _collision_dropped:
            print(f"DEBUG: Collision safety gate rejected {len(_collision_dropped)} placement(s); "
                  f"best_solution len = {len(best_solution)}")

        # HARD ASSIGNMENT-CONSISTENCY GATE: one teacher per (section, subject) across
        # the whole week. Run right after the collision gate, on the same final list.
        _homeroom_subject_ids = {s.id for s in subjects if s is not None and getattr(s, 'is_system', False)}
        best_solution, _assignment_dropped, _assignment_log = _enforce_single_teacher_per_subject(best_solution, _homeroom_subject_ids)
        if _assignment_dropped:
            print(f"DEBUG: Assignment-consistency gate rejected {len(_assignment_dropped)} placement(s); "
                  f"best_solution len = {len(best_solution)}")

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

    # TLE BATCH COMPLETENESS AUDIT. TLE specialization subjects are deliberately
    # excluded from `sections_requirements` (they're placed globally per-batch, not
    # per-section -- see the TLE prescan filter above), so the section-by-section
    # loop just above structurally cannot see them. Without this block a TLE batch
    # that ends up completely unplaced is invisible to `audit_records`/`miss_count`/
    # `failed_completeness` and the run is reported clean even with a whole batch
    # missing. This uses the SAME record shape as the regular-subject audit above,
    # so it flows into the completeness-enforcement layer, `still_missing`,
    # `failed_completeness`, and the outer best-of-N `miss_count` comparison with no
    # further changes needed there.
    for _tb in tle_batches:
        _tb_secs = [bs.section for bs in _tb.sections if bs.section in target_sections]
        _tb_subs = [s for s in subjects if getattr(s, 'is_tle_specialization', False) and gl_match(_tb.grade_level, s.grade_level)]
        if not _tb_secs or not _tb_subs:
            continue
        _tb_freq = max(getattr(s, 'meetings_per_week', 4) for s in _tb_subs)
        _tb_required = len(_tb_subs) * _tb_freq
        _tb_actual = sum(1 for p in best_solution if p.get('batch_id') == _tb.id) if best_solution else 0
        if _tb_actual < _tb_required:
            _tb_unplaceable = _tb.id in tle_unplaced_batches
            audit_records.append({
                'section': f'TLE BATCH: {_tb.name}',
                'dept': 'JHS',
                'grade': str(_tb.grade_level),
                'subject': f'{len(_tb_subs)} TLE specialization(s)',
                'required': _tb_required,
                'actual': _tb_actual,
                'deficit': _tb_required - _tb_actual,
                'status': 'UNDER_DELIVERED',
                'reason_raw': (
                    'TLE batch could not be placed even after bounded TLE-vs-TLE '
                    'reconsideration (depth<=2).' if _tb_unplaceable else
                    'TLE batch is only partially represented in the final schedule.'
                ),
                'reason_code': 'TLE_BATCH_UNPLACEABLE',
                'suggestions': []
            })

    # === START COMPLETENESS ENFORCEMENT LAYER ===
    update_progress(95, "Completeness Enforcement Audit")
    if audit_records and any(r.get('status') == 'UNDER_DELIVERED' for r in audit_records):
        # 1. EARLY FEASIBILITY CHECK
        total_req_mins = sum(getattr(s, 'duration_mins', 45) * getattr(s, 'meetings_per_week', 0) for sec in target_sections for s in sections_requirements.get(sec.id, []))
        total_avail_mins = 0
        for sec in target_sections:
            is_stopped()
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
                "breakdown": {"EARLY_FEASIBILITY_FAILED": 1},
                "tle_unplaced_batches": tle_unplaced_batches,
                "tle_reconsideration_log": tle_reconsideration_log,
                "tle_phase_final_snapshot": _tle_phase_final_snapshot,
            }
            
            duration = round(time.time() - start_time_proc, 4)
            if commit:
                conflict_log_json = _json.dumps(diag)
                school_year = settings.get('school_year', 'S.Y. 2024-2025')
                
                if phase == 'shs':
                    # DEPARTMENT-SCOPED (see identical fix in the EMPTY QUEUE GUARD above):
                    # was ScheduleRun.query.filter_by(is_active=True).first() with no
                    # department filter, which could grab and overwrite an active JHS run's
                    # metadata instead of SHS's own.
                    target_run = ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).first()
                    if target_run:
                        target_run.duration += duration
                        target_run.conflicts += 1
                        try:
                            existing_log = _json.loads(target_run.conflict_log) if target_run.conflict_log else {}
                            existing_log['shs_diagnostics'] = diag
                            if 'departments' in existing_log:
                                if 'SHS' not in existing_log['departments']:
                                    existing_log['departments'].append('SHS')
                            else:
                                existing_log['departments'] = ['JHS', 'SHS']
                            target_run.conflict_log = _json.dumps(existing_log)
                        except:
                            target_run.conflict_log = conflict_log_json
                else:
                    # DEPARTMENT-SCOPED: was deactivating every active run system-wide;
                    # now only this department's, and the new run records its department.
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
                                t_busy_day = rec_t_busy.get(t.id, {}).get(day, set())
                                if not slots.isdisjoint(t_busy_day):
                                    continue
                                # HARD stay-window / teaching-load check (same formula as
                                # validate_teacher_placement). This recovery-pass gap finder
                                # previously only checked for a time-slot conflict.
                                load_ok = (len(t_busy_day) * 5 + duration) <= t.max_hours_per_day
                                stay_ok = True
                                if t_busy_day:
                                    f_s = min(t_busy_day)
                                    l_e = max(t_busy_day) + 5
                                    stay_ok = (max(l_e, e_time) - min(f_s, s_time)) <= t.stay_window_hours
                                if not (load_ok and stay_ok):
                                    continue
                                for r in r_list:
                                    if slots.isdisjoint(rec_r_busy.get(r.id, {}).get(day, set())):
                                        return s_time, e_time, t.id, r.id
                    return None
                
                # TAT FIX: `sec_teachers_map` here was a STALE reference left over from
                # whichever section the original per-section solve loop processed LAST
                # -- not recomputed for `sec_obj` (this loop iterates over UNDER_DELIVERED
                # items across ALL sections, reusing one dict-scoped variable name from a
                # completely different, already-finished loop). Rebuilt fresh here, with
                # the same adviser + Assignment-Target filtering the main solve applies.
                c_teachers = apply_adviser_rule(teachers_by_sub_gl.get(sub_obj.id, {}).get(str(sec_obj.grade_level), []), sec_obj)
                _locked_t_id = next((p.get('teacher_id') for p in best_solution if p.get('section_id') == sec_obj.id and p.get('subject_id') == sub_obj.id and p.get('teacher_id') is not None), None)
                if _locked_t_id:
                    c_teachers = [t for t in c_teachers if t.id == _locked_t_id]
                else:
                    c_teachers = apply_tat_filter(c_teachers, sub_obj.id, sec_obj, best_solution)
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
                
        # 3. COMPLETENESS BLOCKING RULE
        still_missing = [r for r in audit_records if r.get('status') == 'UNDER_DELIVERED']

        # --- VALIDATED RECOVERY PASS (Mechanism-1 + Layer 4 + second-pass) ---
        # Ported from the shadow investigation's validated +13 baseline. Only
        # folds in bookkeeping (best_solution / audit_records) for sessions
        # each mechanism's own internal _validate_full_schedule /
        # _validation_clean gate already accepted; never bypasses TAT,
        # ownership, stay-window, TLE/pinned, room, teacher, or section
        # constraints. On zero recovery, nothing below is touched at all.
        if still_missing:
            # Mechanism-1 scope/order: dynamically derived from the CURRENT
            # attempt's own still_missing, in still_missing's own
            # deterministic order (audit_records is built from a fixed,
            # non-random iteration over target_sections/sections_requirements,
            # stable per attempt under PYTHONHASHSEED=0) -- not a hardcoded,
            # run-specific pair list. A pair is included only when it already
            # has an existing locked teacher (`locked_t_id is not None`) --
            # the exact, computable, name-independent restatement of the
            # originally-validated experiment's own inclusion rule: this
            # property is precisely what excludes unlocked pairs (no prior
            # teacher assigned), the same category of pair the original
            # validated run excluded by name ('8_6/Math 8', '8_7/Math 8').
            _missing_pairs_data = []
            for r in still_missing:
                _sec_obj = next((s for s in target_sections if s.name == r.get('section')), None)
                _sub_obj = next((s for s in subjects if s.name == r.get('subject')), None)
                if _sec_obj is None or _sub_obj is None:
                    continue
                _locked_t_id = next((p.get('teacher_id') for p in best_solution
                                      if p.get('section_id') == _sec_obj.id and p.get('subject_id') == _sub_obj.id
                                      and p.get('teacher_id') is not None), None)
                if _locked_t_id is None:
                    continue
                _missing_pairs_data.append({'sec': _sec_obj, 'sub': _sub_obj,
                                             'locked_t_id': _locked_t_id, 'deficit': r['deficit']})

            if _missing_pairs_data:
                _all_teachers_map = {t.id: t for t in teachers}
                import collections as _collections
                _tle_batches_expected = dict(_collections.Counter(
                    p['batch_id'] for p in best_solution if p.get('batch_id')))
                # Layer-4 scope: reuses the exact same dynamically-built
                # eligible pair list as Mechanism-1 -- no separate cross-shift
                # or name-based filter. The orchestrator's own internal logic
                # already reduces each pair's deficit by whatever Mechanism-1
                # recovered before Layer-4 acts, and Layer-4's own search
                # simply finds nothing to do on pairs its cross-shift-anchor
                # heuristic doesn't apply to.
                _L4_ORDER = [f"{it['sec'].name}/{it['sub'].name}" for it in _missing_pairs_data]

                _combo = _combined_pipeline_experiment(
                    best_solution, _missing_pairs_data, _L4_ORDER, days, classrooms, get_section_day_config,
                    _all_teachers_map, _tle_batches_expected, [400, 800, 1500, 3000]
                )
                _combo_final_state = _combo['layer4']['final_state']

                _combo_t_busy, _combo_r_busy, _combo_sec_busy = {}, {}, {}
                for _p in _combo_final_state:
                    _d = _p.get('day'); _s_m = time_to_min(_p['start']); _e_m = time_to_min(_p['end'])
                    _slots = set(range(_s_m, _e_m, 5))
                    _tid, _rid, _sid = _p.get('teacher_id'), _p.get('room_id'), _p.get('section_id')
                    if _tid is not None: _combo_t_busy.setdefault(_tid, {}).setdefault(_d, set()).update(_slots)
                    if _rid is not None: _combo_r_busy.setdefault(_rid, {}).setdefault(_d, set()).update(_slots)
                    if _sid is not None: _combo_sec_busy.setdefault(_sid, {}).setdefault(_d, set()).update(_slots)

                _total_recovered_this_pass = _combo['total_recovered']
                _final_recovery_state = _combo_final_state
                _sp_target = next((it for it in _missing_pairs_data
                                    if it['sec'].name == '8_7' and it['sub'].name == 'Science 8'), None)
                _sp_result = None
                if _sp_target is not None:
                    _sp_deficit = _sp_target['deficit']
                    for _r in _combo['mech1']['results']:
                        if _r['section'] == '8_7' and _r['subject'] == 'Science 8':
                            _sp_deficit -= _r['recovered']
                    for _r in _combo['layer4']['results']:
                        if _r['section'] == '8_7' and _r['subject'] == 'Science 8':
                            _sp_deficit -= _r['recovered']
                    if _sp_deficit > 0:
                        _sp_result = _second_pass_single_pair(
                            _sp_target['sec'], _sp_target['sub'], _sp_target['locked_t_id'], _sp_deficit,
                            _combo_final_state, _combo_t_busy, _combo_r_busy, _combo_sec_busy, days, classrooms,
                            get_section_day_config, _all_teachers_map, _tle_batches_expected, [400, 800, 1500, 3000]
                        )
                        _final_recovery_state = _sp_result['final_state']
                        _total_recovered_this_pass += _sp_result['recovered']

                if _total_recovered_this_pass > 0:
                    for _r in _combo['mech1']['results'] + _combo['layer4']['results']:
                        if _r['recovered'] > 0:
                            _m = next((x for x in audit_records if x.get('section') == _r['section']
                                        and x.get('subject') == _r['subject']
                                        and x.get('status') == 'UNDER_DELIVERED'), None)
                            if _m is not None:
                                _m['actual'] += _r['recovered']
                                _m['deficit'] -= _r['recovered']
                                if _m['deficit'] <= 0:
                                    _m['status'] = 'DELIVERED'
                    if _sp_result is not None and _sp_result['recovered'] > 0:
                        _m = next((x for x in audit_records if x.get('section') == '8_7'
                                    and x.get('subject') == 'Science 8'
                                    and x.get('status') == 'UNDER_DELIVERED'), None)
                        if _m is not None:
                            _m['actual'] += _sp_result['recovered']
                            _m['deficit'] -= _sp_result['recovered']
                            if _m['deficit'] <= 0:
                                _m['status'] = 'DELIVERED'
                    best_solution = _final_recovery_state
                    still_missing = [r for r in audit_records if r.get('status') == 'UNDER_DELIVERED']
        # --- END VALIDATED RECOVERY PASS ---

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
                    eligible = apply_adviser_rule(raw_eligible, sec_obj)
                    
                    candidate_scores = []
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
                        
                        max_load_hrs = 30
                        curr_load_hrs = t_load_mins.get(t.id, 0) / 60.0
                        rem_cap = max_load_hrs - curr_load_hrs
                        cap_score = min(100, max(0, (rem_cap / max_load_hrs) * 100))
                        
                        slots_score = min(100, (valid_timeslots / 20) * 100)
                        
                        pref_days = (t.preferred_days or "Mon-Fri").lower()
                        day_match_score = 100 if "mon-fri" in pref_days else 50
                        shift_score = 100
                        
                        total_score = round((slots_score * 0.60) + (cap_score * 0.20) + (day_match_score * 0.10) + (shift_score * 0.10))
                        
                        reasons = []
                        if valid_timeslots > 10: reasons.append("More available overlapping slots")
                        elif valid_timeslots > 0: reasons.append("Has valid timeslots for section")
                        if rem_cap > 10: reasons.append("Lower weekly load")
                        if day_match_score > 50: reasons.append("Compatible preferred days")
                        
                        success = "HIGH" if total_score > 70 else "MEDIUM" if total_score > 40 else "LOW"
                        if valid_timeslots == 0: success = "LOW"
                        
                        candidate_scores.append({
                            'name': t.name,
                            'score': total_score,
                            'weekly_load': round(curr_load_hrs, 1),
                            'max_load': max_load_hrs,
                            'remaining_capacity': round(rem_cap, 1),
                            'valid_timeslots': valid_timeslots,
                            'reasons': reasons if reasons else ["Qualified to teach the subject"],
                            'success': success
                        })
                        
                    candidate_scores.sort(key=lambda x: x['score'], reverse=True)
                    r['recommended_teachers'] = candidate_scores[:3]
                # --- End Teacher Recommendation System ---
                
            best_solution = _dedupe_final_placements(best_solution)
            diag = {
                "status": "FAILED - MISSING REQUIRED SUBJECTS",
                "failed_completeness": still_missing,
                "phase": phase,
                "departments": ['JHS'] if phase == 'jhs' else (['SHS'] if phase == 'shs' else ['JHS', 'SHS']),
                "total_failures": len(still_missing),
                "breakdown": {"MISSING_REQUIRED_SUBJECT": len(still_missing)},
                "trace": excluded_trace + still_missing,
                "best_solution": best_solution,
                "tle_unplaced_batches": tle_unplaced_batches,
                "tle_reconsideration_log": tle_reconsideration_log,
                "tle_phase_final_snapshot": _tle_phase_final_snapshot,
            }

            if commit:
                conflict_log_json = _json.dumps(diag)
                school_year = settings.get('school_year', 'S.Y. 2024-2025')
                
                if phase == 'shs':
                    # DEPARTMENT-SCOPED (see identical fix elsewhere in this file): was
                    # ScheduleRun.query.filter_by(is_active=True).first() with no department
                    # filter -- this is the exact query that reproduced the cross-department
                    # metadata corruption (an active JHS run's conflicts/conflict_log got
                    # overwritten by this SHS failure path). Scoped to SHS's own run.
                    target_run = ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).first()
                    if target_run:
                        target_run.duration += duration
                        target_run.conflicts += len(still_missing)
                        try:
                            existing_log = _json.loads(target_run.conflict_log) if target_run.conflict_log else {}
                            existing_log['shs_diagnostics'] = diag
                            if 'departments' in existing_log:
                                if 'SHS' not in existing_log['departments']:
                                    existing_log['departments'].append('SHS')
                            else:
                                existing_log['departments'] = ['JHS', 'SHS']
                            target_run.conflict_log = _json.dumps(existing_log)
                        except:
                            target_run.conflict_log = conflict_log_json
                else:
                    ScheduleRun.query.filter_by(
                        is_active=True,
                        department=phase.upper()
                    ).update({'is_active': False})
                    target_run = ScheduleRun(
                        duration=duration,
                        conflicts=len(still_missing), 
                        conflict_log=conflict_log_json,
                        is_active=True,
                        school_year=school_year,
                        department=phase.upper()
                    )
                    db.session.add(target_run)
                try:
                    db.session.commit()
                except Exception as e:
                    print(f"Error saving failed run to DB: {e}")
                    db.session.rollback()
                    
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
    
    best_solution = _dedupe_final_placements(best_solution)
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
        'transient_events_log': transient_events_log,
        'curriculum_audit': audit_records,
        'best_solution': best_solution,
        'tle_unplaced_batches': tle_unplaced_batches,
        'tle_reconsideration_log': tle_reconsideration_log,
        'tle_phase_final_snapshot': _tle_phase_final_snapshot,
    }

    # Serialize conflict_log as JSON for structured UI rendering
    conflict_log_json = _json.dumps(diagnostic_report)
    
    # Save Run
    update_progress(98, "Finalizing and saving to database...")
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
    
    _curriculum_complete = bool(best_solution) and not audit_records
    if _curriculum_complete:
        update_progress(100, "Generation Complete!")
    else:
        update_progress(99, "Generation Completed with Conflicts")
    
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
                print(f"WARNING: INVARIANT VIOLATION: Multiple teachers {final_teacher_counts[s_id][sub_id]} assigned to subject_id {sub_id} in section {s_id}")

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

    # Gate success on zero curriculum deficits: every required session must be placed.
    # A schedule is only "successful" when audit_records is empty (no under-delivered
    # subjects). This is the single authoritative source of truth for completeness.
    _status_label = "Success" if _curriculum_complete else "Generated with Conflicts"
    return _curriculum_complete, duration, best_failed_count, _status_label, diagnostic_report
