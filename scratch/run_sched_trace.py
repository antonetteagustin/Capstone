import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from scheduler import generate_schedule
import threading

captured_solution = None

def tracer(frame, event, arg):
    global captured_solution
    if event == 'return' and frame.f_code.co_name == 'generate_schedule':
        # capture locals
        if 'best_solution' in frame.f_locals:
            captured_solution = frame.f_locals['best_solution']
        elif 'fifth_pass_placements' in frame.f_locals:
            captured_solution = frame.f_locals.get('best_solution', []) + frame.f_locals['fifth_pass_placements']
    return tracer

with app.app_context():
    sys.settrace(tracer)
    success, duration, conflicts, reason, diag = generate_schedule(
        phase='all', commit=False, mode='PRECHECK', ignore_db_state=True
    )
    sys.settrace(None)
    
    print(f"Captured solution length: {len(captured_solution) if captured_solution else 'None'}")
    if captured_solution:
        j6_placements = [p for p in captured_solution if p.get('section_name') == 'J6']
        print(f"J6 Total Placements: {len(j6_placements)}")
        
        for d in ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']:
            day_placements = sorted([p for p in j6_placements if p.get('day') == d], key=lambda x: x.get('start'))
            print(f"\n{d}: {len(day_placements)} subjects")
            for p in day_placements:
                print(f"  {p.get('start')}-{p.get('end')} | {p.get('subject_name')}")
