import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from scheduler import generate_schedule

with app.app_context():
    success, duration, conflicts, reason, diag = generate_schedule(
        phase='all', commit=False, mode='PRECHECK', ignore_db_state=True
    )
    
    print(f"Reason: {reason}")
    if reason == 'Missing Required Subjects':
        trace = diag.get('trace', [])
        print(f"Still missing: {len(diag.get('failed_completeness', []))}")
        
        # Let's extract the actual schedule placed for J6
        # Trace has the 'best_solution' embedded? No, the best solution isn't returned directly in the diagnostic if it fails in completeness.
        # But wait, we can just run the schedule, get `final_violations_log` and `transient_events_log` from best_details... wait generate_schedule returns (success, duration, conflicts, reason, diag).
        # We need the `best_solution`. Let's hack it:
