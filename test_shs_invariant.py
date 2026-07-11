import os
import sys
from app import app, db
from scheduler import generate_schedule

def test_shs_invariant():
    with app.app_context():
        # Clean schedule and runs
        from app import Schedule, ScheduleRun
        Schedule.query.delete()
        ScheduleRun.query.delete()
        db.session.commit()
        
        print("Running JHS (required before SHS)...")
        generate_schedule(phase='jhs')
        print("Running SHS...")
        try:
            success, dur, fails, status, diag = generate_schedule(phase='shs')
            print(f"SHS Success: {success}")
            
            # Extract Gen Chem audit records
            audit = diag.get('curriculum_audit', [])
            gen_chem_audits = [a for a in audit if 'Gen Chem' in a.get('subject', '')]
            
            if not gen_chem_audits:
                print("No over/under delivery reported for Gen Chem!")
            else:
                for a in gen_chem_audits:
                    print(a)
                    
            print("Finished cleanly without invariant violation exception!")
        except Exception as e:
            print(f"Exception triggered: {e}")

if __name__ == '__main__':
    test_shs_invariant()
