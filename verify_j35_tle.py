"""
Verify Final Placement of J35 TLE
"""
import sys
import json
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.append('.')
from app import app
from models import Schedule, ScheduleRun, Section, Subject, Teacher

def run():
    with app.app_context():
        target_sec = 'J35'
        target_sub = 'TLE'
        
        run = ScheduleRun.query.filter_by(is_active=True).first()
        if not run:
            print("No active run.")
            return
            
        print(f"Active Run: {run.id}")
        
        # 1. Parse Conflict Log
        conflict_log = {}
        try:
            conflict_log = json.loads(run.conflict_log or '{}')
        except:
            pass
            
        trace = conflict_log.get('trace', [])
        failed_days = []
        for item in trace:
            if isinstance(item, dict) and item.get('section') == target_sec and item.get('subject') == target_sub:
                failed_days.append(item.get('day'))
                
        print(f"Failed days in trace for {target_sec} {target_sub}: {failed_days}")
        
        # 2. Check Curriculum Audit
        audit = conflict_log.get('curriculum_audit', [])
        under_delivered = False
        deficit = 0
        req = 0
        act = 0
        for item in audit:
            if item.get('section') == target_sec and item.get('subject') == target_sub:
                under_delivered = True
                deficit = item.get('deficit')
                req = item.get('required')
                act = item.get('actual')
                break
                
        # 3. Check Final Schedule
        sec_obj = Section.query.filter_by(name=target_sec).first()
        sub_obj = Subject.query.filter(Subject.name.ilike(target_sub), Subject.department=='JHS').first()
        
        scheds = Schedule.query.filter_by(run_id=run.id, section_id=sec_obj.id, subject_id=sub_obj.id).all()
        
        print(f"\nFinal Schedule for {target_sec} {target_sub} ({len(scheds)} sessions):")
        for s in scheds:
            t = Teacher.query.get(s.teacher_id)
            print(f"  - {s.day_of_week} {s.start_time}-{s.end_time} w/ {t.name}")
            
        expected_freq = sub_obj.meetings_per_week
        print(f"\nExpected Frequency: {expected_freq}")
        print(f"Actual Placed: {len(scheds)}")
        
        print("\n--- CLASSIFICATION ---")
        if len(scheds) == expected_freq:
            print("🟢 RECOVERED - FC occurred but final schedule contains the session")
        elif len(scheds) > 0 and len(scheds) < expected_freq:
            print(f"🟡 PARTIALLY RECOVERED - session moved but curriculum audit still reports under-delivery (Req: {req}, Act: {act})")
        else:
            print("🔴 NOT RECOVERED - session does not exist in final schedule and remains under-delivered")

if __name__ == '__main__':
    run()
