import os
import sys
import json
from collections import defaultdict
from app import app
from models import db, Schedule, ScheduleRun, Section, Subject, Setting
from scheduler import generate_schedule

def run_test_case(time_cfg=None):
    with app.app_context():
        # Apply time config
        if time_cfg:
            for k, v in time_cfg.items():
                s = Setting.query.filter_by(key=k).first()
                if s: s.value = v
                else: db.session.add(Setting(key=k, value=v))
            db.session.commit()
            
        Schedule.query.delete()
        ScheduleRun.query.delete()
        db.session.commit()
        
        def progress(p, msg): pass
        
        success, duration, conflicts, reason, diag_report = generate_schedule(phase='all', progress_callback=progress, commit=True, ignore_db_state=True)
        
        # We can extract the audit directly from diag_report
        missing = [x for x in diag_report.get('curriculum_audit', []) if x.get('deficit', 0) > 0]
                    
        return {
            'success': success,
            'conflicts': conflicts,
            'missing': missing,
            'diag': diag_report
        }

if __name__ == "__main__":
    print("Running baseline verification...")
    baseline = run_test_case()
    
    print("Running 15 generation tests for starvation analysis...")
    starvation_stats = []
    for i in range(15):
        print(f"Run {i+1}/15...")
        res = run_test_case()
        starvation_stats.append(res['missing'])
        
    print("Running time sensitivity tests...")
    times = [
        {'jhs_shift_start': '07:00', 'jhs_shift_end': '17:00'},
        {'jhs_shift_start': '07:30', 'jhs_shift_end': '17:00'},
        {'jhs_shift_start': '08:00', 'jhs_shift_end': '17:00'},
        {'jhs_shift_start': '07:00', 'jhs_shift_end': '16:00'}
    ]
    time_sens_stats = []
    for t in times:
        print(f"Running with {t}...")
        res = run_test_case(t)
        time_sens_stats.append({'cfg': t, 'missing_count': len(res['missing']), 'conflicts': res['conflicts']})
        
    with open('audit_results.json', 'w') as f:
        json.dump({
            'baseline': baseline,
            'starvation': starvation_stats,
            'time_sensitivity': time_sens_stats
        }, f, indent=2)
    
    print("Done. Wrote audit_results.json")
