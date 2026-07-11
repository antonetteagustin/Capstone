import sys
sys.path.append('.')
from app import app
from scheduler import generate_schedule
from models import Schedule, ScheduleRun, Subject, Classroom

def run():
    with app.app_context():
        run_obj = ScheduleRun.query.filter_by(is_active=True).first()
        if not run_obj:
            return
            
        subs_to_check = [
            ('Programming', 44, 'Computer Lab'),
            ('Gen Bio 1', 42, 'Biochem Lab'),
            ('Gen Phy 1', 43, 'Physics Lab')
        ]
        
        all_passed = True
        
        for name, expected_id, expected_name in subs_to_check:
            sub = Subject.query.filter(Subject.name.ilike(f'%{name}%'), Subject.department=='SHS').first()
            if not sub: continue
                
            scheds = Schedule.query.filter_by(run_id=run_obj.id, subject_id=sub.id).all()
            print(f"\n--- Checking '{name}' ---")
            
            lab_assignments = []
            other_labs = []
            
            for s in scheds:
                room = Classroom.query.get(s.room_id) if s.room_id else None
                if room and room.room_type == 'Laboratory':
                    if s.room_id == expected_id:
                        lab_assignments.append(s)
                    else:
                        other_labs.append(room.name)
                        
            if other_labs:
                print(f"  [!] FAILED: Found assigned to WRONG LABS: {set(other_labs)}")
                all_passed = False
            else:
                if len(lab_assignments) > 0:
                    print(f"  [OK] {len(lab_assignments)} lab sessions correctly assigned to {expected_name}.")
                    print(f"  [OK] No sessions were incorrectly assigned to other labs.")
                else:
                    print(f"  [-] No lab sessions scheduled (strict fallback blocking).")
                    
        print("\n" + ("🟢 Verification Passed" if all_passed else "🔴 Verification Failed"))

if __name__ == '__main__':
    run()
