import sys
sys.path.insert(0, r'c:\Users\82XM011NPH\Downloads\July 2')
from app import app
from scheduler import generate_schedule, time_to_min
from models import Section, Subject, Teacher, Classroom, Setting

with app.app_context():
    settings = {s.key: s.value for s in Setting.query.all()}
    
    # Run the scheduler to get diag
    success, duration, conflicts, reason, diag = generate_schedule(
        phase='jhs', commit=False, mode='PRECHECK', ignore_db_state=True
    )
    
    still_missing = diag.get('failed_completeness', [])
    
    print("--- STEP 1 & 2: INCOMPLETE REQUIREMENTS & ROOT CAUSE ---")
    for item in still_missing:
        sec = Section.query.filter_by(name=item['section']).first()
        sub = Subject.query.filter_by(name=item['subject'], department=item['dept']).first()
        
        # Determine root cause based on reason_raw
        raw = item['reason_raw']
        rc = "OTHER"
        if "No valid teacher-room-timeslot combination exists" in raw:
            rc = "SHIFT_CAPACITY_EXHAUSTED" # Likely physical space ran out
        
        print(f"Section: {item['section']}, GL: {item['grade']}, Subject: {item['subject']}")
        print(f"  Req: {item['required']}, Act: {item['actual']}, Def: {item['deficit']}")
        print(f"  Reason: {raw}")
        print(f"  Classified Root Cause: [{rc}]")
        print(f"  Assigned Teacher: N/A, Candidate Teachers: N/A, Rooms: N/A, Slots: N/A")
        print()

    print("--- STEP 3: PER-GRADE CAPACITY ANALYSIS ---")
    days = settings.get('active_days', 'Monday,Tuesday,Wednesday,Thursday,Friday').split(',')
    
    for grade in [7, 8, 9, 10]:
        secs = Section.query.filter_by(department='JHS', grade_level=str(grade)).all()
        # Calculate available mins based on shift
        avail_mins = 0
        if secs:
            # We'll just approximate from J1 settings for now
            sec = secs[0]
            for day in days:
                is_am = settings.get(f'jhs_am_grade_{grade}') in ['active', 'on']
                is_pm = settings.get(f'jhs_pm_grade_{grade}') in ['active', 'on']
                spec_days = settings.get("jhs_special_days", "").split(",")
                is_special = settings.get("jhs_special_enabled") == "yes" and day in spec_days
                if is_pm and not is_am:
                    s = time_to_min(settings.get("jhs_special_pm_start" if is_special else "jhs_pm_start", "12:00"))
                    e = time_to_min(settings.get("jhs_special_pm_end" if is_special else "jhs_pm_end", "18:00"))
                    bs = time_to_min(settings.get("jhs_pm_special_break_start" if is_special else "jhs_pm_break_start", "14:30"))
                    be = time_to_min(settings.get("jhs_pm_special_break_end" if is_special else "jhs_pm_break_end", "15:00"))
                else:
                    s = time_to_min(settings.get("jhs_special_am_start" if is_special else "jhs_am_start", "06:00"))
                    e = time_to_min(settings.get("jhs_special_am_end" if is_special else "jhs_am_end", "12:00"))
                    bs = time_to_min(settings.get("jhs_am_special_break_start" if is_special else "jhs_am_break_start", "09:00"))
                    be = time_to_min(settings.get("jhs_am_special_break_end" if is_special else "jhs_am_break_end", "09:30"))
                avail_mins += max(0, (e - s) - (be - bs))

        # Calculate required mins
        req_mins = 0
        req_mins_excl_tle = 0
        all_subs = Subject.query.filter_by(department='JHS').all()
        for sub in all_subs:
            # Check GL match
            if str(grade) in str(sub.grade_level).split(',') or str(sub.grade_level) in ['All', '7,8,9,10']:
                d = getattr(sub, 'duration_mins', 0)
                m = getattr(sub, 'meetings_per_week', 0)
                if m > 0 and d:
                    req_mins += d * m
                    if not getattr(sub, 'is_tle_specialization', False):
                        req_mins_excl_tle += d * m
                        
        print(f"Grade {grade} Analysis:")
        print(f"  Weekly available instructional minutes (per section): {avail_mins}")
        print(f"  Total required minutes (additive): {req_mins}")
        print(f"  Total required minutes EXCLUDING TLE batch specializations: {req_mins_excl_tle}")
        print(f"  Number of sections: {len(secs)}")
        print(f"  Result: {'PASS' if avail_mins >= req_mins_excl_tle else 'FAIL'}")
        print()

    print("--- STEP 4: SUBJECT-BY-SUBJECT AUDIT ---")
    for sub in all_subs:
        print(f"Subject: {sub.name} (GL: {sub.grade_level})")
        print(f"  meetings_per_week: {getattr(sub, 'meetings_per_week', 'N/A')}")
        print(f"  duration_mins: {getattr(sub, 'duration_mins', 'N/A')}")
        print(f"  is_system: {getattr(sub, 'is_system', False)}")
        
        tc = 0
        for t in Teacher.query.all():
            if sub.name in (t.subjects or ''):
                tc += 1
        print(f"  teacher count: {tc}")
        print()
