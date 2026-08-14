"""
CHECK ACTIVE RUNS
=================
Print active schedule runs.
Read-only.
"""
from app import app
from models import ScheduleRun

with app.app_context():
    runs = ScheduleRun.query.all()
    print("Schedule Runs:")
    for r in runs:
        print(f"  ID={r.id}, Department={r.department}, Active={r.is_active}, Conflicts={r.conflicts}")
