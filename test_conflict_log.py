from app import app
from models import ScheduleRun
import json

with app.app_context():
    run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    if run.conflict_log:
        try:
            log = json.loads(run.conflict_log)
            print("Failed Assignments:", log.get('failed_assignments', 0))
            for trace in log.get('trace', []):
                print(f"{trace.get('section')} - {trace.get('subject')}: {trace.get('reason_raw') or trace.get('reason_code')}")
        except Exception as e:
            print("Error parsing:", e)
    else:
        print("No conflict log.")
