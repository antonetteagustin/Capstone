from app import app
from models import ScheduleRun

with app.app_context():
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    if active_run:
        print(active_run.conflict_log[:1000])
