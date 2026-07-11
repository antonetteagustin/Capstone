import sys
sys.path.insert(0, r'c:\Users\82XM011NPH\Downloads\June 26')
from app import app, db
import app as app_module
from models import Section, Teacher
import scheduler

target_lines = {1922, 2065, 2067}

def trace_calls(frame, event, arg):
    if event == 'call':
        if frame.f_code.co_name == 'generate_schedule':
            return trace_lines
    return None

def trace_lines(frame, event, arg):
    if event == 'line':
        lineno = frame.f_lineno
        if lineno in target_lines:
            local_vars = frame.f_locals
            if lineno == 1922:
                sec = local_vars.get('sec')
                print(f"TRACE [1922]: ENTERING REBALANCING PASS. Current section in scope: {getattr(sec, 'name', 'None')}")
            elif lineno == 2065:
                cf = local_vars.get('current_failed', [])
                print(f"TRACE [2065]: Before cleanup. current_failed count: {len(cf)}")
                for idx, f in enumerate(cf):
                    print(f"   -> Failed subject: {f.get('subject')} in section {f.get('section')}")
            elif lineno == 2067:
                cf = local_vars.get('current_failed', [])
                fm = local_vars.get('final_missing', [])
                sec = local_vars.get('sec')
                print(f"TRACE [2067]: After cleanup.")
                print(f"   -> final_missing for {getattr(sec, 'name', 'None')}: {fm}")
                print(f"   -> current_failed count: {len(cf)}")
                for idx, f in enumerate(cf):
                    print(f"   -> Remaining failed subject: {f.get('subject')} in section {f.get('section')}")
    return trace_lines

with app.app_context():
    orig_gmf = app_module.get_missing_fields

    def mock_gmf(obj):
        res = orig_gmf(obj)
        if isinstance(res, str) and 'Adviser' in res:
            parts = [p.strip() for p in res.split(',')]
            parts = [p for p in parts if p != 'Adviser']
            return ', '.join(parts) if parts else ''
        return res
    
    app_module.get_missing_fields = mock_gmf
    
    print('Running UNMODIFIED scheduler with sys.settrace...')
    
    # Inject a failure for One_7
    for sec in Section.query.all():
        if sec.name == 'One_7':
            reqs = scheduler.sections_requirements.get(sec.id, [])
            if reqs:
                reqs[0].duration_mins = 1000
                reqs[0].meetings_per_week = 5
    
    sys.settrace(trace_calls)

    try:
        stats = scheduler.generate_schedule(phase='jhs', diagnostic_mode=True, ignore_db_state=True)
    finally:
        sys.settrace(None)
        app_module.get_missing_fields = orig_gmf
        
    if isinstance(stats, tuple):
        complete = stats[0]
        fails = stats[2]
        status = stats[3]
    else:
        fails = stats.get('unresolved_conflicts_count')
        status = 'Success' if stats.get('success') else 'Failure'
        
    print(f'\nScheduler returned -> Status: {status}, Missing Count: {fails}')
