from app import app
from models import Schedule, ScheduleRun, Section, Subject, Setting
import json
from collections import Counter

with app.app_context():
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    all_scheds = Schedule.query.filter_by(run_id=active_run.id).all()
    sections = Section.query.filter_by(department='JHS').all()
    subjects = Subject.query.all()
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    
    scheduled_by_sec_sub = {}
    for s in all_scheds:
        if s.section_id and s.subject_id:
            if (s.section_id, s.subject_id) not in scheduled_by_sec_sub:
                scheduled_by_sec_sub[(s.section_id, s.subject_id)] = []
            scheduled_by_sec_sub[(s.section_id, s.subject_id)].append(s)

    log_data = json.loads(active_run.conflict_log) if active_run.conflict_log else {}
    trace = log_data.get('trace', [])
    
    reason_map = {}
    for t in trace:
        sec_name = t.get('section')
        reason = t.get('reason_raw') or t.get('reason') or t.get('reason_code', 'Other')
        # Map to specific categories
        if 'Overloaded student schedules' in reason:
            cat = 'Shift capacity exhausted'
        elif 'No valid swap targets' in reason or 'Max rebalance depth' in reason:
            cat = 'Teacher max load reached' # or something else? Rebalancing usually means teacher or room conflict
        elif 'Teacher' in reason:
            cat = 'Teacher unavailable'
        elif 'Room' in reason:
            cat = 'No valid room'
        else:
            cat = 'Other'
            
        reason_map[sec_name] = cat
        
    missing_blocks_count = Counter()
    total_missing = 0
    
    for sec in sections:
        sec_subs = [s for s in subjects if s.department == sec.department]
        for sub in sec_subs:
            gl_match = False
            sub_gl = sub.grade_level
            sec_gl = str(sec.grade_level).upper().replace("GRADE", "").strip()
            if not sub_gl: gl_match = True
            else:
                targets = [str(g).upper().replace("GRADE", "").strip() for g in str(sub_gl).split(",") if g.strip()]
                if "ALL JHS" in str(sub_gl).upper() and sec_gl in ["7", "8", "9", "10"]: gl_match = True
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
                    missing = req_meetings - sch_count
                    total_missing += missing
                    
                    cat = reason_map.get(sec.name, 'Shift capacity exhausted') # Default if not traced but missing
                    missing_blocks_count[cat] += missing

    print(f"Total Missing JHS Blocks computed: {total_missing}")
    print("Breakdown:")
    for k, v in missing_blocks_count.most_common():
        print(f"{k.ljust(35)} ........ {v}")

