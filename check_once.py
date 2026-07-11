"""
Quick script to check if unresolvable items are algorithmically abandoned or truly impossible.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app
from scheduler import generate_schedule

def run_once():
    with app.app_context():
        success, duration, conflicts, reason, diag = generate_schedule(
            phase='jhs', commit=False, mode='GENERATION', 
            ignore_db_state=True, stop_check=lambda: False
        )
        
        audit = diag.get('curriculum_audit', [])
        unresolvable = [r for r in audit if r.get('deficit', 0) > 0]
        
        if not unresolvable:
            print("No unresolvable items found.")
            return
            
        print(f"Found {len(unresolvable)} unresolvable items:")
        for r in unresolvable:
            print(f"\nSection: {r['section']} | Subject: {r['subject']} | Missing: {r['deficit']}")
            print(f"Reason: {r['reason_raw']}")

if __name__ == '__main__':
    run_once()
