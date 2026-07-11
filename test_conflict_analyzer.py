import os
import sys
import json
from app import app
from models import ScheduleRun, db

def test_conflict_suggestions():
    with app.app_context():
        latest_run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
        if not latest_run:
            print("No schedule runs found.")
            return

        from conflict_analyzer import generate_suggestions
        suggs = generate_suggestions(latest_run.id)
        print("Suggestions for latest run (ID {}):".format(latest_run.id))
        print(json.dumps(suggs, indent=2))

if __name__ == '__main__':
    test_conflict_suggestions()
