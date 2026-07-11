import os
from app import app, db
from models import ScheduleRun, Classroom
from app import get_all_active_schedules, get_classroom_shift_grids, Setting

with app.app_context():
    active_runs = ScheduleRun.query.filter_by(is_active=True).all()
    run_ids = [r.id for r in active_runs]
    schedules = get_all_active_schedules(run_ids) if run_ids else []
    
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    
    r = Classroom.query.filter_by(building='JHS').first()
    if r:
        print(f"Room: {r.name}")
        grids = get_classroom_shift_grids(r, schedules, settings_dict, is_condensed=True)
        for g in grids:
            print(f"Shift: {g['shift']}")
            sections = g['grid'].get('assigned_sections')
            print(f"Sections type: {type(sections)}, count: {len(sections) if sections else 0}")
            if sections:
                print(f"First few: {[s.name for s in sections[:5]]}")
    else:
        print("No JHS classrooms")
