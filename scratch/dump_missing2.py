import sys
sys.path.insert(0, r'c:\Users\82XM011NPH\Downloads\July 2')
from app import app
from scheduler import generate_schedule

with app.app_context():
    success, duration, conflicts, reason, diag = generate_schedule(
        phase='all', commit=False, mode='PRECHECK', ignore_db_state=True
    )
    
    print('REASON:', reason)
    if reason == 'Missing Required Subjects':
        still_missing = diag.get('failed_completeness', [])
        print(f'MISSING ITEMS: {len(still_missing)}')
        for item in still_missing:
            print(f"Section: {item['section']} (Dept: {item['dept']}, Grade: {item['grade']})")
            print(f"  Missing Subject: {item['subject']}")
            print(f"  Expected: {item['required']}, Actual: {item['actual']}, Deficit: {item['deficit']}")
            print(f"  Reason: {item['reason_raw']}")
