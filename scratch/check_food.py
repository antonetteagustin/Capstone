import sys, os, io
sys.path.insert(0, r'c:\Users\82XM011NPH\Downloads\July 2')
from app import app
from dataset_validator import run_validation

with app.app_context():
    from models import Subject, Classroom
    s = Subject.query.filter(Subject.name.ilike('%food%')).first()
    
    old_stdout = sys.stdout
    sys.stdout = io.StringIO()
    report = run_validation()
    sys.stdout = old_stdout
    
    issues = getattr(report, 'issues', [])
    
    validator_flags_it = any('Food and Beverages' in str(getattr(iss, 'entity', '')) for iss in issues)
    print(f'Appears in dataset_validator (POST)? {validator_flags_it}')
    
    for iss in issues:
        entity = str(getattr(iss, 'entity', ''))
        if 'Food and Beverages' in entity:
            print(f'  - {getattr(iss, "check", "")}: {getattr(iss, "detail", "")}')
            
    # Check GET endpoint logic
    get_endpoint_flags_it = False
    if getattr(s, 'requires_lab', False) and getattr(s, 'lab_room_id', None):
        lab_room = Classroom.query.get(s.lab_room_id)
        if lab_room is None:
            get_endpoint_flags_it = True
    print(f'Appears in /admin/schedule/diagnostics (GET)? {get_endpoint_flags_it}')
    
    # Check scheduler.py
    from scheduler import filter_incomplete
    valid_subjects = filter_incomplete([s], 'Subject')
    skipped = len(valid_subjects) == 0
    print(f'Skipped by scheduler.py (filter_incomplete)? {skipped}')
