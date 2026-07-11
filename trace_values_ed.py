import sys
import os
from app import app, db
from scheduler import generate_schedule

def trace_j35_values_ed():
    with app.app_context():
        # Clear DB before run
        from app import Schedule, db
        Schedule.query.delete()
        db.session.commit()
        
        success, duration, conflicts, status, diagnostics = generate_schedule(phase='jhs')
        
        best_solution = diagnostics.get('best_solution', [])
        
        from models import Section, Subject
        sections = {s.id: s.name for s in Section.query.all()}
        j35_values = [p for p in best_solution if sections.get(p.get('section_id')) == 'J35' and 'Values' in p.get('subject_name', '')]
        print(f"J35 Values Education placements:")
        for p in j35_values:
            print(f"Day: {p.get('day')} Start: {p.get('start')} Pinned: {p.get('is_pinned')} Name: {p.get('subject_name')}")

if __name__ == '__main__':
    trace_j35_values_ed()
