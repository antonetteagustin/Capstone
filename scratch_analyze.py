import sys
from collections import defaultdict
from app import app
from models import db, ScheduleRun, Schedule, Section, Subject, Teacher

def analyze():
    with app.app_context():
        latest_run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
        if not latest_run:
            print("OVERALL STATUS: NOT OK")
            print("- System: No schedules found")
            return
        
        subjects = Subject.query.filter(Subject.is_system == False, Subject.data_status == 'Complete').all()
        teachers = {t.id: t for t in Teacher.query.all()}
        sections = {s.id: s for s in Section.query.all()}
        
        schedules = Schedule.query.filter(Schedule.run_id == latest_run.id).all()
        
        # We need to compute total minutes per day for each teacher
        teacher_daily_load = defaultdict(lambda: defaultdict(int)) # [teacher_id][day] = mins
        
        # 1. Subject with missing or invalid assignment
        # For each section, which subjects does it need?
        # Actually, maybe it means globally: each Subject must have at least one teacher assigned to it?
        # Or for every section-subject requirement, is there a valid teacher?
        # Let's collect all section-subject pairs that are required
        
        jhs_issues = set()
        shs_issues = set()
        
        def add_issue(dept, msg):
            if dept == 'JHS':
                jhs_issues.add(msg)
            else:
                shs_issues.add(msg)
                
        def _gl_match(req_gl, target_gl_str):
            if not target_gl_str: return True
            req = str(req_gl).upper().replace("GRADE", "").strip()
            if not req: return True
            targets = [str(g).upper().replace("GRADE", "").strip() for g in str(target_gl_str).split(",") if g.strip()]
            if "ALL JHS" in str(target_gl_str).upper() and req in ["7", "8", "9", "10"]: return True
            if "ALL SHS" in str(target_gl_str).upper() and req in ["11", "12"]: return True
            return any(req == t or (len(req) >= 1 and req in t) for t in targets)

        def _time_to_min(ts):
            h, m = map(int, ts.split(":"))
            return h * 60 + m
            
        for sched in schedules:
            dur = _time_to_min(sched.end_time) - _time_to_min(sched.start_time)
            teacher_daily_load[sched.teacher_id][sched.day_of_week] += dur
            
        tba_teacher_ids = {t.id for t in teachers.values() if t.name.lower() == 'tba'}

        # Evaluate Subjects missing assignments
        for sec in sections.values():
            if sec.data_status != 'Complete': continue
            dept = sec.department
            sec_scheds = [s for s in schedules if s.section_id == sec.id]
            sched_sub_ids = {s.subject_id for s in sec_scheds}
            
            for sub in subjects:
                if sub.department != dept: continue
                if not _gl_match(sec.grade_level, sub.grade_level): continue
                if dept == 'SHS' and sec.track and sub.track:
                    sec_tracks = [t.strip().upper() for t in sec.track.split(',')]
                    if sub.track.strip().upper() not in sec_tracks:
                        continue
                
                # Check if subject is scheduled for this section
                if sub.id not in sched_sub_ids:
                    add_issue(dept, f"{sub.name} (Missing for {sec.name})")
                else:
                    # check if assigned to TBA
                    for s in sec_scheds:
                        if s.subject_id == sub.id and s.teacher_id in tba_teacher_ids:
                            add_issue(dept, f"{sub.name} (TBA/Invalid teacher for {sec.name})")

        # Check teacher loads
        for t_id, days in teacher_daily_load.items():
            t = teachers[t_id]
            if t.name.lower() == 'tba': continue
            max_mins = t.max_hours_per_day
            for day, mins in days.items():
                if mins > max_mins:
                    # Find which department to blame? Blame the teacher's home department.
                    dept = t.department if t.department in ['JHS', 'SHS'] else 'JHS' # default
                    if t.department == 'Both':
                        # Find where they teach most
                        dept = 'JHS' # fallback
                    add_issue(dept, f"{t.name} exceeds load on {day} ({mins}m > {max_mins}m)")

        # Print output format
        jhs_ok = len(jhs_issues) == 0
        shs_ok = len(shs_issues) == 0
        
        print(f"JHS STATUS: {'OK' if jhs_ok else 'NOT OK'}")
        print(f"SHS STATUS: {'OK' if shs_ok else 'NOT OK'}")
        print(f"OVERALL STATUS: {'OK' if jhs_ok and shs_ok else 'NOT OK'}")
        
        if not jhs_ok or not shs_ok:
            print("\nIssues:")
            for issue in sorted(jhs_issues):
                print(f"- JHS: {issue}")
            for issue in sorted(shs_issues):
                print(f"- SHS: {issue}")

if __name__ == "__main__":
    analyze()
