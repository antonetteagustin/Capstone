import sys
sys.path.insert(0, r'c:\Users\82XM011NPH\Downloads\July 2')
from app import app
from scheduler import generate_schedule
from models import Section, Subject

with app.app_context():
    success, duration, conflicts, reason, diag = generate_schedule(
        phase='all', commit=False, mode='PRECHECK', ignore_db_state=True
    )
    
    print('REASON:', reason)
    if reason == 'Missing Required Subjects':
        still_missing = diag.get('failed_completeness', [])
        print(f'MISSING ITEMS: {len(still_missing)}')
        for item in still_missing:
            print(item.keys())
            sec_id = item.get('section_id')
            sub_id = item.get('subject_id')
            sec = Section.query.get(sec_id) if sec_id else None
            sub = Subject.query.get(sub_id) if sub_id else None
            if sec and sub:
                print(f'Section: {sec.name} (GL: {sec.grade_level}, Track: {sec.track}, Dept: {sec.department})')
                print(f'  Missing Subject: {sub.name} (GL: {sub.grade_level}, Dept: {sub.department}, System: {getattr(sub, "is_system", False)})')
                print(f'  Expected: {item.get("expected")}, Actual: {item.get("actual")}, Deficit: {item.get("deficit")}')
            else:
                print('Missing sec or sub object', sec_id, sub_id)
