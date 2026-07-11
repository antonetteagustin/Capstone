from app import app
from models import ScheduleRun
import json
from collections import Counter

with app.app_context():
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    if not active_run:
        print("No active run found.")
        exit(1)
        
    try:
        log_data = json.loads(active_run.conflict_log)
        jhs_diag = log_data.get('jhs_diagnostics', [])
        
        counter = Counter()
        for diag in jhs_diag:
            # diag contains: section, dept, grade, day, reason, subject, needs_mins, avail_mins, classification
            classification = diag.get('classification', 'Other')
            reason = diag.get('reason', '')
            counter[classification] += 1
            
        print("JHS Diagnostics Breakdown:")
        for k, v in counter.items():
            print(f"{k}: {v}")
            
        # Also print sample reasons
        print("\nSample Reasons:")
        for diag in jhs_diag[:5]:
            print(f"Sec: {diag.get('section')}, Subj: {diag.get('subject')}, Class: {diag.get('classification')}, Reason: {diag.get('reason')}")
            
    except Exception as e:
        print(f"Error parsing log: {e}")
