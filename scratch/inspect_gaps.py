import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from scheduler import generate_schedule

with app.app_context():
    # Run a full schedule to get the exact output for J6
    success, duration, conflicts, reason, diag = generate_schedule(
        phase='all', commit=False, mode='PRECHECK', ignore_db_state=True
    )
    
    print(f"Schedule generated. Success: {success}, Reason: {reason}")
    trace = diag.get('trace', [])
    
    # In diagnostic mode or from the actual DB log, we'd look at final_violations.
    # But since we just want to see the SCHEDULED blocks for J6, 
    # we can try to intercept the `best_solution` variable from `generate_schedule` using a dirty trick or just read `run_output.txt` if available.
    # Wait, I'll just monkey patch `scheduler._forward_check` or something?
    # No, I can just parse `output_verify_final_fixed.txt` if it exists.
    # Better yet, I'll modify the `diag` dictionary inside `scheduler.py` to return `best_solution` as well!
    # I can't modify `scheduler.py`.
    pass
