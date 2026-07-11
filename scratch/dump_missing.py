import sys
sys.path.insert(0, r'c:\Users\82XM011NPH\Downloads\July 2')
from app import app
from scheduler import generate_schedule

with app.app_context():
    # Make sure we don't hit the EARLY_FEASIBILITY_FAILED first by modifying the timeout or it just fails?
    # Wait, earlier it failed with EARLY_FEASIBILITY_FAILED for JHS.
    # If the user says "The scheduler now fails with: Generation failed: Missing Required Subjects",
    # they must have fixed the JHS shift hours or we are testing SHS.
    # Let's see what happens!
    success, duration, conflicts, reason, diag = generate_schedule(
        phase='all', commit=False, mode='PRECHECK', ignore_db_state=True
    )
    
    print('REASON:', reason)
    if reason == 'Missing Required Subjects':
        still_missing = diag.get('failed_completeness', [])
        print(f'MISSING ITEMS: {len(still_missing)}')
        for item in still_missing:
            sec = item.get('section')
            sub = item.get('subject')
            print(f'Section: {sec.name} (GL: {sec.grade_level}, Track: {sec.track}, Dept: {sec.department})')
            print(f'  Missing Subject: {sub.name} (GL: {sub.grade_level}, Dept: {sub.department}, System: {getattr(sub, "is_system", False)})')
            print(f'  Expected: {item.get("expected")}, Actual: {item.get("actual")}, Deficit: {item.get("deficit")}')
    elif reason == 'EARLY_FEASIBILITY_FAILED':
        print('WAIT: It is still failing with EARLY_FEASIBILITY_FAILED.')
        print('Let us manually trigger the audit for SHS since JHS might be blocked.')
