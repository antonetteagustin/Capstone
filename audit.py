from app import app, db
from models import Schedule, ScheduleRun, Section, Subject, Teacher, Setting
from scheduler import get_expected_duration

with app.app_context():
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    if not active_run:
        print("No active run found.")
        exit(1)

    all_scheds = Schedule.query.filter_by(run_id=active_run.id).all()
    sections = Section.query.all()
    subjects = Subject.query.all()
    
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    
    # Map what is actually scheduled
    scheduled_by_sec_sub = {}
    for s in all_scheds:
        if s.section_id and s.subject_id:
            if (s.section_id, s.subject_id) not in scheduled_by_sec_sub:
                scheduled_by_sec_sub[(s.section_id, s.subject_id)] = []
            scheduled_by_sec_sub[(s.section_id, s.subject_id)].append(s)

    # 1. Verification of Missing Subject Assignments
    print("--- 1. MISSING SUBJECT ASSIGNMENTS & TLE SPECIALIZATIONS ---")
    missing_issues = []
    tle_issues = []
    
    for sec in sections:
        sec_subs = [s for s in subjects if s.department == sec.department]
        for sub in sec_subs:
            # Replicate the logic from app.py to match eligible subjects
            if sec.department == 'SHS':
                sec_track_str = sec.track.name if sec.track else ''
                sub_track_str = ','.join([t.name for t in sub.tracks]) if sub.tracks else ''
                if sec_track_str and sub_track_str:
                    reqs = [t.strip().upper() for t in sec_track_str.split(",")]
                    targets = [t.strip().upper() for t in sub_track_str.split(",")]
                    if not any(r in targets for r in reqs):
                        continue
            gl_match = False
            sub_gl = sub.grade_level
            sec_gl = str(sec.grade_level).upper().replace("GRADE", "").strip()
            if not sub_gl: gl_match = True
            else:
                targets = [str(g).upper().replace("GRADE", "").strip() for g in str(sub_gl).split(",") if g.strip()]
                if "ALL JHS" in str(sub_gl).upper() and sec_gl in ["7", "8", "9", "10"]: gl_match = True
                elif "ALL SHS" in str(sub_gl).upper() and sec_gl in ["11", "12"]: gl_match = True
                elif any(sec_gl == t or (len(sec_gl) >= 1 and sec_gl in t) for t in targets): gl_match = True
            
            if gl_match:
                req_meetings = sub.meetings_per_week or 0
                if getattr(sub, 'requires_lab', False):
                    req_meetings = (getattr(sub, 'lecture_sessions', 0) or 0) + (getattr(sub, 'lab_sessions', 0) or 0)
                
                spec_extra_name = settings_dict.get(f'{sec.department.lower()}_special_extra_subject', '').strip()
                if req_meetings == 0 and spec_extra_name and sub.name.strip() == spec_extra_name:
                    req_meetings = 1
                    
                scheds = scheduled_by_sec_sub.get((sec.id, sub.id), [])
                sch_count = len(scheds)
                
                if req_meetings > 0 and sch_count < req_meetings:
                    is_tle = getattr(sub, 'is_tle_specialization', False) or 'TLE' in sub.name.upper()
                    
                    details = {
                        'section': sec.name,
                        'subject': sub.name,
                        'is_tle': is_tle,
                        'req_meetings': req_meetings,
                        'sch_count': sch_count,
                        'scheds': [(s.day_of_week, s.start_time, s.end_time, s.teacher.name if s.teacher else 'No Teacher') for s in scheds]
                    }
                    missing_issues.append(details)
                    if is_tle:
                        tle_issues.append(details)

    for iss in missing_issues[:20]: # Print first 20 to avoid huge logs
        print(f"Section: {iss['section']} | Subject: {iss['subject']} | Required: {iss['req_meetings']} | Scheduled: {iss['sch_count']}")
        for s in iss['scheds']:
            print(f"   -> {s[0]} {s[1]}-{s[2]} ({s[3]})")
    if len(missing_issues) > 20:
        print(f"... and {len(missing_issues) - 20} more.")

    print("\n--- 2. TLE SPECIALIZATIONS (Sample) ---")
    for iss in tle_issues[:20]:
        print(f"TLE Issue - Section: {iss['section']} | Subject: {iss['subject']} | Scheduled: {iss['sch_count']}/{iss['req_meetings']}")

    print("\n--- GENERATION HISTORY LOGS ---")
    try:
        import os
        for logf in ['schedule_debug.log', 'scheduler.log', 'app.log']:
            if os.path.exists(logf):
                print(f"\\nLOG: {logf}")
                with open(logf, 'r') as f:
                    lines = f.readlines()
                    for line in lines[-50:]:
                        if 'unplaced' in line.lower() or 'failed' in line.lower() or 'timeout' in line.lower() or 'overloaded' in line.lower() or 'diagnostics' in line.lower():
                            print(line.strip())
    except FileNotFoundError:
        pass
        
    print("\n--- SCHEDULER COMPLETION SUMMARY ---")
    jhs_req = 0; jhs_sch = 0
    shs_req = 0; shs_sch = 0
    
    for sec in sections:
        sec_subs = [s for s in subjects if s.department == sec.department]
        for sub in sec_subs:
            if sec.department == 'SHS':
                sec_track_str = sec.track.name if sec.track else ''
                sub_track_str = ','.join([t.name for t in sub.tracks]) if sub.tracks else ''
                if sec_track_str and sub_track_str:
                    reqs = [t.strip().upper() for t in sec_track_str.split(",")]
                    targets = [t.strip().upper() for t in sub_track_str.split(",")]
                    if not any(r in targets for r in reqs):
                        continue
            gl_match = False
            sub_gl = sub.grade_level
            sec_gl = str(sec.grade_level).upper().replace("GRADE", "").strip()
            if not sub_gl: gl_match = True
            else:
                targets = [str(g).upper().replace("GRADE", "").strip() for g in str(sub_gl).split(",") if g.strip()]
                if "ALL JHS" in str(sub_gl).upper() and sec_gl in ["7", "8", "9", "10"]: gl_match = True
                elif "ALL SHS" in str(sub_gl).upper() and sec_gl in ["11", "12"]: gl_match = True
                elif any(sec_gl == t or (len(sec_gl) >= 1 and sec_gl in t) for t in targets): gl_match = True
            
            if gl_match:
                req_meetings = sub.meetings_per_week or 0
                if getattr(sub, 'requires_lab', False):
                    req_meetings = (getattr(sub, 'lecture_sessions', 0) or 0) + (getattr(sub, 'lab_sessions', 0) or 0)
                
                spec_extra_name = settings_dict.get(f'{sec.department.lower()}_special_extra_subject', '').strip()
                if req_meetings == 0 and spec_extra_name and sub.name.strip() == spec_extra_name:
                    req_meetings = 1
                    
                scheds = scheduled_by_sec_sub.get((sec.id, sub.id), [])
                sch_count = len(scheds)
                
                if sec.department == 'JHS':
                    jhs_req += req_meetings
                    jhs_sch += min(sch_count, req_meetings)
                else:
                    shs_req += req_meetings
                    shs_sch += min(sch_count, req_meetings)

    print(f"JHS - Required Blocks: {jhs_req}, Scheduled Blocks: {jhs_sch}, Missing Blocks: {jhs_req - jhs_sch}")
    print(f"SHS - Required Blocks: {shs_req}, Scheduled Blocks: {shs_sch}, Missing Blocks: {shs_req - shs_sch}")

