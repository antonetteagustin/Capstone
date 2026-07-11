import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import ScheduleRun
import json

with app.app_context():
    r = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    if r and r.conflict_log:
        d = json.loads(r.conflict_log)
        for x in d.get('trace', []):
            if x['section'] == 'J1' and x['day'] == 'Friday':
                print(f"{x['subject']}: {x['reason_code']} - {x['reason_raw']}")
