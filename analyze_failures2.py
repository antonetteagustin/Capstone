from app import app
from models import ScheduleRun
import json
from collections import Counter

with app.app_context():
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    if active_run and active_run.conflict_log:
        log_data = json.loads(active_run.conflict_log)
        trace = log_data.get('trace', [])
        
        counter = Counter()
        for t in trace:
            reason = t.get('reason_raw') or t.get('reason') or t.get('reason_code', 'Unknown')
            counter[reason] += 1
            
        print("Breakdown:")
        for k, v in counter.items():
            print(f"{k} ........ {v}")
