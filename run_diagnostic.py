"""
DB RUNS DIAGNOSTIC
==================
Query and check schedule records for all active runs.
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from app import app
from models import db, Schedule, ScheduleRun

def run_diagnostic():
    with app.app_context():
        active_runs = ScheduleRun.query.filter_by(is_active=True).all()
        print(f"Total Active Runs: {len(active_runs)}")
        for r in active_runs:
            count = Schedule.query.filter_by(run_id=r.id).count()
            print(f"  * Run ID: {r.id}, Dept: {r.department}, Schedules count: {count}")
            
        print("\nAll schedule runs in DB:")
        for r in ScheduleRun.query.order_by(ScheduleRun.id.desc()).limit(10).all():
            count = Schedule.query.filter_by(run_id=r.id).count()
            print(f"  * Run ID: {r.id}, Created: {r.created_at}, Dept: {r.department}, Active: {r.is_active}, Count: {count}")

if __name__ == '__main__':
    run_diagnostic()
