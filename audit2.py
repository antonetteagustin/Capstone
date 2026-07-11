from app import app, db
from models import Setting, Section
from scheduler import get_section_day_config, days

app.app_context().push()

all_days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

def audit_section(sec_name, dept):
    sec = Section.query.filter_by(name=sec_name).first()
    if not sec:
        sec = Section.query.filter_by(department=dept).first()
    
    print(f'--- {dept} ---')
    total_cap = 0
    for d in all_days:
        cfg = get_section_day_config(sec, d)
        is_spec = cfg['is_special']
        break_mins = sum((b_e - b_s) for b_s, b_e in cfg['breaks'])
        cap = (cfg['end'] - cfg['start']) - break_mins
        
        print(f'{d}: {"SPECIAL" if is_spec else "REGULAR"} ({cap} min capacity)')
        if d in days:
            total_cap += cap
    print(f'Total Weekly Capacity (Active Days {days}): {total_cap} min\n')

audit_section('J1', 'JHS')
audit_section('11-STEM-A', 'SHS')
