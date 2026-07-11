import sys
import json
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.append('.')
from app import app
from app import prepare_schedule_grid, prepare_condensed_grid
from models import Schedule, ScheduleRun, Subject, Section, Classroom

def extract_cells(grid_data):
    cells = []
    grid = grid_data['grid']
    for t, day_dict in grid.items():
        for d, sch in day_dict.items():
            if sch and not isinstance(sch, str):
                cells.append({
                    'slot': t,
                    'day': d,
                    'subject': sch.subject.name,
                    'room': sch.room.name if sch.room else None,
                    'teacher': sch.teacher.name if sch.teacher else None
                })
    return cells

def run():
    with app.app_context():
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if not active_run:
            print("No active run")
            return
            
        print(f"Active Run: {active_run.id}")
        
        # We know Programming is in SHS. Let's find a section that has Programming.
        sub = Subject.query.filter(Subject.name.ilike('%Programming%')).first()
        scheds = Schedule.query.filter_by(run_id=active_run.id, subject_id=sub.id).all()
        if not scheds:
            print("No programming schedules found.")
            return
            
        # Get the first section that has programming
        sec_id = scheds[0].section_id
        sec = Section.query.get(sec_id)
        print(f"Testing Section: {sec.name}")
        
        # 1. Preview Logic:
        # admin_setup fetches ALL schedules for the active run
        all_schedules = Schedule.query.filter_by(run_id=active_run.id).all()
        
        # Global bounds
        from app import get_global_schedule_bounds
        g_start, g_end = get_global_schedule_bounds()
        
        preview_grid = prepare_schedule_grid(sec.id, 'section', all_schedules, force_start=g_start, force_end=g_end)
        preview_cells = extract_cells(preview_grid)
        
        # 2. Export Logic:
        # _export_document fetches ONLY schedules for this section
        section_schedules = Schedule.query.filter_by(section_id=sec.id, run_id=active_run.id).all()
        export_grid = prepare_condensed_grid(sec.id, 'section', section_schedules)
        export_cells = extract_cells(export_grid)
        
        # Compare
        print(f"\nPreview cells ({len(preview_cells)}):")
        for c in sorted(preview_cells, key=lambda x: (x['day'], x['slot'])):
            if 'Programming' in c['subject']:
                print(f"  {c['day']} {c['slot']} | {c['subject']} | Room: {c['room']} | Teacher: {c['teacher']}")
            
        print(f"\nExport cells ({len(export_cells)}):")
        for c in sorted(export_cells, key=lambda x: (x['day'], x['slot'])):
            if 'Programming' in c['subject']:
                print(f"  {c['day']} {c['slot']} | {c['subject']} | Room: {c['room']} | Teacher: {c['teacher']}")

if __name__ == '__main__':
    run()
