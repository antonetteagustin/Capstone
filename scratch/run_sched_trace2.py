import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from scheduler import generate_schedule
from models import Section

captured_solution = None

def tracer(frame, event, arg):
    global captured_solution
    if event == 'return' and frame.f_code.co_name == 'generate_schedule':
        if 'best_solution' in frame.f_locals:
            captured_solution = frame.f_locals.get('best_solution', []) + frame.f_locals.get('fifth_pass_placements', [])
    return tracer

with app.app_context():
    sys.settrace(tracer)
    generate_schedule(phase='all', commit=False, mode='PRECHECK', ignore_db_state=True)
    sys.settrace(None)
    
    sec = Section.query.filter_by(name='J6').first()
    j6_placements = [p for p in captured_solution if p.get('section_id') == sec.id]
    
    print(f"J6 Placements: {len(j6_placements)}")
    for d in ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']:
        day_p = sorted([p for p in j6_placements if p.get('day') == d], key=lambda x: x.get('start'))
        print(f"\n{d}: {len(day_p)} subjects")
        for p in day_p:
            print(f"  {p.get('start')}-{p.get('end')} | {p.get('subject_name')}")
