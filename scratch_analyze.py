import sys
import os
import json
import random
from collections import defaultdict

# Determinism
os.environ['PYTHONHASHSEED'] = '0'

from app import app
from models import Teacher, Section, Subject, db

def time_to_min(t_str):
    try:
        h, m = map(int, str(t_str).split(':'))
        return h * 60 + m
    except:
        return 0

def get_shift(sec):
    gl = str(sec.grade_level).upper().replace('GRADE', '').strip()
    return 'AM' if gl in ['7', '10'] else 'PM'

def analyze_schedules():
    import scheduler as sched
    
    # 1. Run Baseline
    db.session.rollback()
    random.seed(42)
    _, _, _, _, report_base = sched.generate_schedule(phase='jhs', commit=False, diagnostic_mode=True, enable_cross_shift_heuristic=False)
    sol_base = report_base.get('best_solution', [])
    db.session.rollback()
    
    # 2. Run Production
    random.seed(42)
    _, _, _, _, report_prod = sched.generate_schedule(phase='jhs', commit=False, diagnostic_mode=True, enable_cross_shift_heuristic=True)
    sol_prod = report_prod.get('best_solution', [])
    db.session.rollback()
    
    sections = {s.id: s for s in Section.query.all()}
    subjects = {s.id: s for s in Subject.query.all()}
    teachers = {t.id: t for t in Teacher.query.all()}
    
    # Identify cross-shift teachers in prod
    teacher_shifts = defaultdict(set)
    for p in sol_prod:
        tid = p.get('teacher_id')
        sec_id = p.get('section_id')
        if tid and sec_id in sections and sections[sec_id].department == 'JHS':
            teacher_shifts[tid].add(get_shift(sections[sec_id]))
            
    cross_tids = {tid for tid, shifts in teacher_shifts.items() if 'AM' in shifts and 'PM' in shifts}
    
    # Analyze BMRamos on Wednesday as a case study
    target_names = ["BMRamos", "PRRNaval", "ElGana"]
    target_tids = [tid for tid, t in teachers.items() if t.name in target_names]
    
    print("\n================ DETAILED SCHEDULE COMPARISON =================")
    for tid in target_tids:
        tname = teachers[tid].name
        print(f"\nTeacher: {tname}")
        
        for sol_label, sol_data in [("Baseline", sol_base), ("Production (Heuristic)", sol_prod)]:
            t_pl = [p for p in sol_data if p.get('teacher_id') == tid]
            t_pl_by_day = defaultdict(list)
            for p in t_pl:
                t_pl_by_day[p['day']].append(p)
                
            print(f"--- {sol_label} Placements ---")
            for day in sorted(t_pl_by_day.keys()):
                placements = sorted(t_pl_by_day[day], key=lambda x: time_to_min(x['start']))
                starts = [time_to_min(p['start']) for p in placements]
                ends = [time_to_min(p['end']) for p in placements]
                span = max(ends) - min(starts)
                
                print(f"  {day} (Span: {span}m, Limit: {teachers[tid].stay_window_hours}m):")
                for p in placements:
                    sec = sections.get(p['section_id'])
                    sub = subjects.get(p['subject_id'])
                    sec_name = sec.name if sec else "None"
                    sub_name = sub.name if sub else "None"
                    shift = get_shift(sec) if sec else "None"
                    print(f"    {p['start']}-{p['end']} | {sub_name} in {sec_name} ({shift})")

if __name__ == '__main__':
    with app.app_context():
        analyze_schedules()
