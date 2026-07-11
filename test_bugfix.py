"""
Verify Bug Fix
"""
import sys
import json
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.append('.')
from app import app
from scheduler import generate_schedule
from models import ScheduleRun

def check_app_status():
    run = ScheduleRun.query.filter_by(is_active=True).first()
    if not run: return "No active run"
    try:
        c_log = json.loads(run.conflict_log or '{}')
        trace = c_log.get('trace', [])
        
        jhs_issues = []
        for f in trace:
            if not isinstance(f, dict): continue
            level = f.get('classification_level', 'FAILURE')
            # inferred dept
            sec_name = f.get('section', '')
            inferred_dept = f.get('dept')
            if not inferred_dept:
                if 'Grade 11' in sec_name or 'Grade 12' in sec_name: inferred_dept = 'SHS'
                elif 'Grade' in sec_name: inferred_dept = 'JHS'
            if inferred_dept == 'JHS':
                jhs_issues.append({'level': level, 'section': sec_name, 'subject': f.get('subject', '')})
                
        has_failure = any(i['level'] == 'FAILURE' for i in jhs_issues)
        has_adaptation = any(i['level'] == 'ADAPTATION' for i in jhs_issues)
        if has_failure: return "NOT OK"
        if has_adaptation: return "WARNING"
        return "OK"
    except Exception as e:
        return f"Error: {e}"

def run():
    with app.app_context():
        print("Running generation...")
        # run scheduler
        generate_schedule(phase='all', commit=True)
        
        # Verify
        print("\n--- VERIFICATION ---")
        run = ScheduleRun.query.filter_by(is_active=True).first()
        c_log = json.loads(run.conflict_log or '{}')
        trace = c_log.get('trace', [])
        
        # Check if J35 TLE is in trace
        j35_in_trace = any(t.get('section') == 'J35' and t.get('subject') == 'TLE' for t in trace if isinstance(t, dict))
        print(f"J35 TLE in diagnostics trace: {j35_in_trace}")
        
        # Check audit
        audit = c_log.get('curriculum_audit', [])
        j35_deficit = next((i.get('deficit') for i in audit if i.get('section') == 'J35' and i.get('subject') == 'TLE'), None)
        print(f"J35 TLE curriculum deficit: {j35_deficit}")
        
        # Overall status
        status = check_app_status()
        print(f"Overall Status: {status}")

if __name__ == '__main__':
    run()
