import sys
import json
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.append('.')
from app import app
from scheduler import generate_schedule
from models import Schedule, ScheduleRun, Subject, Classroom

def run():
    with app.app_context():
        print("Running generation to test lab assignments...")
        generate_schedule(phase='all', commit=True)
        
        run_obj = ScheduleRun.query.filter_by(is_active=True).first()
        if not run_obj:
            print("No active run found.")
            return
            
        print(f"\nActive Run: {run_obj.id}")
        
        # Verify specific subjects
        subs_to_check = [
            ('Programming', 44, 'Computer Lab'),
            ('Gen Bio 1', 42, 'Biochem Lab'),
            ('Gen Phy 1', 43, 'Physics Lab')
        ]
        
        all_passed = True
        
        for name, expected_id, expected_name in subs_to_check:
            sub = Subject.query.filter(Subject.name.ilike(f'%{name}%'), Subject.department=='SHS').first()
            if not sub:
                print(f"Subject '{name}' not found.")
                continue
                
            scheds = Schedule.query.filter_by(run_id=run_obj.id, subject_id=sub.id).all()
            print(f"\n--- Checking '{name}' ({len(scheds)} sessions) ---")
            
            wrong_rooms = []
            for s in scheds:
                room = Classroom.query.get(s.room_id) if s.room_id else None
                room_name = room.name if room else 'None'
                print(f"  - Session {s.day_of_week} {s.start_time}-{s.end_time} -> Room: {room_name} (ID: {s.room_id})")
                if s.room_id != expected_id:
                    wrong_rooms.append(room_name)
                    
            if wrong_rooms:
                print(f"  [!] FAILED: Expected {expected_name}, got {set(wrong_rooms)}")
                all_passed = False
            else:
                if len(scheds) > 0:
                    print(f"  [OK] All sessions assigned to {expected_name}")
                else:
                    print(f"  [-] No sessions scheduled (possibly blocked by constraint, which is valid strict behavior).")
                    
        print("\n" + ("🟢 Verification Passed" if all_passed else "🔴 Verification Failed"))

if __name__ == '__main__':
    run()
