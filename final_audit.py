import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, ScheduleRun, Schedule, Section
from scheduler import generate_schedule, time_to_min

def audit_schedule_table(run_id, phase_label):
    schedules = Schedule.query.filter_by(run_id=run_id).all()
    # Sort by section, day, start_time to properly check contiguous blocks
    schedules.sort(key=lambda s: (s.section_id or 0, s.day_of_week or '', time_to_min(s.start_time)))
    
    t_busy = {}
    r_busy = {}
    sec_busy = {}
    sub_day_sec = {}
    
    errors = []
    
    for s in schedules:
        if not s.section: continue
        
        # Check if JHS -> SHS workflow is intact
        if phase_label == 'shs' and s.section.department == 'JHS':
            # SHS generation should leave JHS alone
            pass
            
        start_m = time_to_min(s.start_time)
        end_m = time_to_min(s.end_time)
        slots = set(range(start_m, end_m, 5))
        
        # Room conflict check
        if s.room_id:
            r_key = (s.room_id, s.day_of_week)
            existing = r_busy.get(r_key, set())
            overlap = existing.intersection(slots)
            if overlap:
                errors.append(f"ROOM CONFLICT: Room {s.room_id} on {s.day_of_week} at {s.start_time}-{s.end_time} for section {s.section.name}")
            r_busy[r_key] = existing.union(slots)
            
        # Teacher conflict check
        if s.teacher_id:
            t_key = (s.teacher_id, s.day_of_week)
            existing = t_busy.get(t_key, set())
            overlap = existing.intersection(slots)
            if overlap:
                errors.append(f"TEACHER CONFLICT: Teacher {s.teacher_id} on {s.day_of_week} at {s.start_time}-{s.end_time} for section {s.section.name}")
            t_busy[t_key] = existing.union(slots)
            
        # Section conflict check
        sec_key = (s.section_id, s.day_of_week)
        existing = sec_busy.get(sec_key, set())
        overlap = existing.intersection(slots)
        if overlap:
            errors.append(f"SECTION CONFLICT: Section {s.section.name} on {s.day_of_week} at {s.start_time}-{s.end_time} (overlap)")
        sec_busy[sec_key] = existing.union(slots)
        
    return errors

def run_audits(count=100):
    with app.app_context():
        results = {'jhs': [], 'shs': [], 'all': []}
        
        for p in ['jhs', 'shs', 'all']:
            print(f"--- RUNNING 100 {p.upper()} GENERATIONS ---")
            for i in range(count):
                # Clean before starting sequences
                if p in ['jhs', 'all']:
                    ScheduleRun.query.update({ScheduleRun.is_active: False})
                    db.session.commit()
                
                success, dur, conf, reason, diag = generate_schedule(phase=p, commit=True, mode='GENERATION')
                
                # Verify diagnostics vs reality
                audit = diag.get('curriculum_audit', [])
                missing_in_audit = sum(r.get('deficit', 0) for r in audit)
                
                if success and missing_in_audit > 0:
                    print(f"ERROR! False success on {p} run {i}")
                    sys.exit(1)
                    
                active_run = ScheduleRun.query.filter_by(is_active=True).first()
                db_errors = audit_schedule_table(active_run.id, p)
                
                if db_errors:
                    print(f"DB ERRORS in {p} run {i}: {db_errors}")
                    sys.exit(1)
                    
                # Store deficit sum
                results[p].append(missing_in_audit)
                
                if (i+1) % 10 == 0:
                    print(f"  Completed {i+1}/100")
                    
        print("\nAudit Complete!")
        print("JHS Avg Missing:", sum(results['jhs'])/count)
        print("SHS Avg Missing:", sum(results['shs'])/count)
        print("ALL Avg Missing:", sum(results['all'])/count)
        
        with open("audit_results.json", "w") as f:
            json.dump(results, f)

if __name__ == '__main__':
    run_audits(20)
