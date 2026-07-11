from app import app, db, admin_reset_schedule, admin_schedule_diagnostics, ScheduleRun, Schedule
import json
from scheduler import generate_schedule

def get_json(res):
    if isinstance(res, tuple):
        res = res[0]
    return res.get_json()

def run_tests():
    with app.test_request_context('/admin/schedule/diagnostics'):
        from flask_login import login_user
        from models import User
        admin = User.query.filter_by(role='admin').first()
        if admin:
            login_user(admin)
        else:
            print('No admin user found.')
            return

        print('--------------------------------------------------')
        print('TEST 1: Fresh Reset')
        admin_reset_schedule()
        res = admin_schedule_diagnostics()
        data = get_json(res)
        j_issues = len(data.get('jhs_issues', []))
        s_issues = len(data.get('shs_issues', []))
        print(f'JHS Issues: {j_issues}')
        print(f'SHS Issues: {s_issues}')
        print(f'Total Issues: {j_issues + s_issues}')

        print('--------------------------------------------------')
        print('TEST 2: JHS ONLY GENERATION')
        admin_reset_schedule()
        try:
            generate_schedule(phase='jhs', commit=True, mode='GENERATION')
        except Exception as e:
            print("Ignoring generation error:", e)
        res = admin_schedule_diagnostics()
        data = get_json(res)
        j_issues = len(data.get('jhs_issues', []))
        s_issues_list = data.get('shs_issues', [])
        s_issues = len(s_issues_list)
        missing = len([i for i in s_issues_list if i.get('type') == 'Missing Sessions'])
        print(f'JHS Issues: {j_issues}')
        print(f'SHS Total Issues: {s_issues}')
        print(f'SHS Missing Sessions: {missing}')
        print(f'42 SHS false positives reproduced: {"YES" if missing > 0 else "NO"}')

        print('--------------------------------------------------')
        print('TEST 3: SHS ONLY GENERATION')
        admin_reset_schedule()
        # Mock active run phase to shs
        run = ScheduleRun(is_active=True, conflict_log=json.dumps({'phase': 'shs'}))
        db.session.add(run)
        db.session.commit()
        res = admin_schedule_diagnostics()
        data = get_json(res)
        j_issues = len([i for i in data.get('jhs_issues', []) if i.get('type') == 'Missing Sessions'])
        s_issues = len(data.get('shs_issues', []))
        print(f'JHS Missing Sessions: {j_issues} (Expected 0 since skipped)')
        print(f'SHS Issues: {s_issues}')

        print('--------------------------------------------------')
        print('TEST 4: GENERATE ALL')
        admin_reset_schedule()
        run = ScheduleRun(is_active=True, conflict_log=json.dumps({'phase': 'all'}))
        db.session.add(run)
        db.session.commit()
        res = admin_schedule_diagnostics()
        data = get_json(res)
        j_issues = len([i for i in data.get('jhs_issues', []) if i.get('type') == 'Missing Sessions'])
        s_issues = len([i for i in data.get('shs_issues', []) if i.get('type') == 'Missing Sessions'])
        print(f'JHS Missing Sessions: {j_issues} (Should be > 0 if empty)')
        print(f'SHS Missing Sessions: {s_issues} (Should be > 0 if empty)')

        print('--------------------------------------------------')
        print('TEST 5: BACKWARD COMPATIBILITY')
        admin_reset_schedule()
        run = ScheduleRun(is_active=True, conflict_log='invalid_json')
        db.session.add(run)
        db.session.commit()
        res = admin_schedule_diagnostics()
        data = get_json(res)
        j_issues = len([i for i in data.get('jhs_issues', []) if i.get('type') == 'Missing Sessions'])
        s_issues = len([i for i in data.get('shs_issues', []) if i.get('type') == 'Missing Sessions'])
        print(f'JHS Missing Sessions: {j_issues} (Should be > 0 if empty)')
        print(f'SHS Missing Sessions: {s_issues} (Should be > 0 if empty)')

run_tests()
