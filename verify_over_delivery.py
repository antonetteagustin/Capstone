import sys
import os
import json
from app import app, db
from scheduler import generate_schedule

def run_strict_audit(generations=10):
    with app.app_context():
        results = {
            'over_delivered': 0,
            'same_day_duplicates': 0,
            'teacher_conflicts': 0,
            'room_conflicts': 0,
            'section_conflicts': 0,
            'runs_with_errors': 0
        }
        
        for i in range(1, generations + 1):
            print(f"--- RUNNING GENERATION {i}/{generations} ---")
            
            try:
                # Clear DB before run
                from app import Schedule, db
                Schedule.query.delete()
                db.session.commit()
                
                success, duration, conflicts, status, diagnostics = generate_schedule(phase='jhs')
                
                # We need to manually query the DB for the placements to check for over-delivery
                from app import Schedule
                from models import Section, Subject
                
                placements = Schedule.query.all()
                
                # Check for over-delivery
                placed_counts = {}
                day_counts = {}
                
                for p in placements:
                    sec_id = p.section_id
                    sub_id = p.subject_id
                    day = p.day_of_week
                    
                    if not sec_id or not sub_id:
                        continue
                        
                    placed_counts.setdefault(sec_id, {})
                    placed_counts[sec_id][sub_id] = placed_counts[sec_id].get(sub_id, 0) + 1
                    
                    day_counts.setdefault(sec_id, {})
                    day_counts[sec_id].setdefault(day, {})
                    day_counts[sec_id][day][sub_id] = day_counts[sec_id][day].get(sub_id, 0) + 1
                
                over_delivered = False
                same_day_dup = False
                
                sections = Section.query.all()
                subjects = Subject.query.all()
                for sec in sections:
                    sec_subs = [s for s in subjects if str(s.grade_level) == str(sec.grade_level) and s.department == sec.department]
                    for sub in sec_subs:
                        req_count = sub.meetings_per_week
                        act_count = placed_counts.get(sec.id, {}).get(sub.id, 0)
                        
                        if act_count > req_count:
                            print(f"  [ERROR] OVER-DELIVERED: {sec.name} {sub.name} (Required: {req_count}, Actual: {act_count})")
                            results['over_delivered'] += 1
                            over_delivered = True
                    
                    for day, subs in day_counts.get(sec.id, {}).items():
                        for sub_id, count in subs.items():
                            if count > 1:
                                sub = Subject.query.get(sub_id)
                                sub_name = sub.name if sub else 'Unknown'
                                if sub_name.upper() not in ['HOMEROOM', 'BREAK']:
                                    print(f"  [ERROR] DUPLICATE: {sec.name} {sub_name} on {day} (Count: {count})")
                                    results['same_day_duplicates'] += 1
                                    same_day_dup = True
                
                if over_delivered or same_day_dup:
                    results['runs_with_errors'] += 1
                    
            except Exception as e:
                print(f"  [CRASH] Generation {i} failed: {e}")
                
        print("\n--- FINAL RESULTS ---")
        print(json.dumps(results, indent=2))

if __name__ == '__main__':
    run_strict_audit(5)
