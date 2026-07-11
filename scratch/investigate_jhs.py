import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from scheduler import generate_schedule
import json

with app.app_context():
    print("Running scheduler for JHS precheck...")
    try:
        success, duration, conflicts, reason, diag = generate_schedule(
            phase='all', commit=False, mode='PRECHECK', ignore_db_state=True
        )
    except Exception as e:
        print("EXCEPTION:", str(e))
        sys.exit(1)

    print('REASON:', reason)
    print('STATUS:', diag.get('status'))
    
    if reason == 'Missing Required Subjects' or 'FAILED' in str(diag.get('status')):
        still_missing = diag.get('failed_completeness', [])
        if not still_missing:
            print("No still_missing in failed_completeness. Looking for UNDER_DELIVERED in trace...")
            still_missing = [item for item in diag.get('trace', []) if item.get('status') == 'UNDER_DELIVERED']

        print(f'MISSING ITEMS COUNT: {len(still_missing)}')
        
        jhs_missing = [m for m in still_missing if m.get('dept') == 'JHS']
        print(f'JHS MISSING ITEMS COUNT: {len(jhs_missing)}')
        
        for item in jhs_missing:
            print(json.dumps(item))
            
    else:
        print("Schedule generated successfully or failed for another reason.")
