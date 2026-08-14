
import os
import random
from app import app
from scheduler import generate_schedule
from models import db, Teacher, Section, Subject, TeacherAssignmentTarget, ScheduleRun

os.environ['PYTHONHASHSEED'] = '0'

with app.app_context():
    print('==================================================')
    print('REGRESSION VERIFICATION AUDIT')
    print('==================================================')
    random.seed(42)
    print('\n[1] Starting Schedule Generation (SHS)...')
    # Generate schedule and commit it (simulating full lifecycle)
    success, duration, conflicts, reason, report = generate_schedule(phase='SHS', commit=True, mode='GENERATION')
    
    print('\n[2] Completion Statistics and Conflict Counts')
    print(f'Execution Status: {success}')
    print(f'Duration: {duration:.2f}s')
    print(f'Conflict Counts (Unplaced Sessions): {conflicts}')
    
    best_sol = report.get('best_solution', [])
    print(f'Total Scheduled Sessions: {len(best_sol)}')
    
    print('\n[3] Target Assignment Verification')
    targets = TeacherAssignmentTarget.query.all()
    teacher_target_limits = {(tgt.teacher_id, tgt.subject_id): tgt.target_sections for tgt in targets}
    teachers = Teacher.query.all()
    under, over, on_tgt = 0, 0, 0
    for t in teachers:
        for s in Subject.query.filter_by(department='SHS').all():
            target_count = teacher_target_limits.get((t.id, s.id), 0)
            act_count = len(set(p['section_id'] for p in best_sol if p.get('teacher_id') == t.id and p.get('subject_id') == s.id and p.get('section_id') is not None))
            if target_count > 0 or act_count > 0:
                if act_count > target_count: over += 1
                elif act_count < target_count: under += 1
                else: on_tgt += 1
    print(f'Target Matches: {on_tgt}')
    print(f'Under Targets: {under}')
    print(f'Over Targets: {over}')
    
    print('\n[4] Stay Window & Teaching Load Verification')
    # Verify stay window constraints manually on the best solution
    t_placements = {}
    for p in best_sol:
        if p.get('teacher_id'): t_placements.setdefault(p['teacher_id'], []).append(p)
    
    def time_to_min(t_str):
        h, m = t_str.split(':')
        hr = int(h[:2])
        if 'PM' in t_str and hr != 12: hr += 12
        if 'AM' in t_str and hr == 12: hr = 0
        return hr * 60 + int(m[:2])
        
    stay_violations = 0
    load_violations = 0
    for tid, pls in t_placements.items():
        t = next((t for t in teachers if t.id == tid), None)
        if not t or t.name == 'TBA': continue
        
        pls_by_day = {}
        for p in pls: pls_by_day.setdefault(p['day'], []).append(p)
        
        daily_limit = getattr(t, 'max_hours_per_day', 6.0) * 60
        weekly_limit = getattr(t, 'max_hours_per_week', 30.0) * 60
        
        t_weekly_load = 0
        for day, d_pls in pls_by_day.items():
            starts = [time_to_min(p['start']) for p in d_pls]
            ends = [time_to_min(p['end']) for p in d_pls]
            span = max(ends) - min(starts)
            limit = t.stay_window_hours if t.stay_window_hours else 480
            if span > limit:
                stay_violations += 1
                print(f'  [!] Stay Violation: {t.name} on {day} span {span} > {limit}')
            
            # Check daily load
            daily_load = sum((time_to_min(p['end']) - time_to_min(p['start'])) for p in d_pls)
            if daily_load > daily_limit:
                load_violations += 1
                print(f'  [!] Load Violation: {t.name} on {day} load {daily_load} > {daily_limit}')
            t_weekly_load += daily_load
            
        if t_weekly_load > weekly_limit:
            load_violations += 1
            print(f'  [!] Weekly Load Violation: {t.name} load {t_weekly_load} > {weekly_limit}')
            
    print(f'Total Stay Window Violations: {stay_violations}')
    print(f'Total Teaching Load Violations: {load_violations}')
    
    print('\n[5] Database Lifecycle Verification')
    latest_run = ScheduleRun.query.filter_by(department='SHS').order_by(ScheduleRun.id.desc()).first()
    print(f'Latest Run ID: {latest_run.id}')
    print(f'Latest Run Active Status: {latest_run.is_active}')
    
    print('\n==================================================')
    print('AUDIT COMPLETE')
    print('==================================================')

