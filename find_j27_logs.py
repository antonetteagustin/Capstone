from app import app
from models import ScheduleRun
import json

with app.app_context():
    r = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    if r and r.conflict_log:
        data = json.loads(r.conflict_log)
        for key, lst in data.items():
            if isinstance(lst, list):
                j27_items = [item for item in lst if isinstance(item, dict) and item.get('section') == 'J27']
                if j27_items:
                    print(f"--- Key: {key} ---")
                    for x in j27_items:
                        print(x)
