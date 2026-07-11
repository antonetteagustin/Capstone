from app import app, db
from models import Setting, Section
app.app_context().push()

settings = {s.key: s.value for s in Setting.query.all()}
days = settings.get('active_days', 'Monday,Tuesday,Wednesday,Thursday,Friday').split(',')
all_days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

def time_to_min(t_str):
    if not t_str: return 0
    h, m = map(int, str(t_str).split(':'))
    return h * 60 + m

sh_breaks = {
    'JHS_AM': (time_to_min(settings.get('jhs_am_break_start', '09:00')), time_to_min(settings.get('jhs_am_break_end', '09:30'))),
    'JHS_PM': (time_to_min(settings.get('jhs_pm_break_start', '15:00')), time_to_min(settings.get('jhs_pm_break_end', '15:30'))),
    'SHS_BREAK': (time_to_min(settings.get('shs_break_start', '09:30')), time_to_min(settings.get('shs_break_end', '10:00'))),
    'SHS_LUNCH': (time_to_min(settings.get('shs_lunch_start', '12:00')), time_to_min(settings.get('shs_lunch_end', '13:00'))),
    'JHS_AM_SPECIAL': (time_to_min(settings.get('jhs_am_special_break_start', '08:40')), time_to_min(settings.get('jhs_am_special_break_end', '09:10'))),
    'JHS_PM_SPECIAL': (time_to_min(settings.get('jhs_pm_special_break_start', '14:40')), time_to_min(settings.get('jhs_pm_special_break_end', '15:10'))),
    'SHS_SPECIAL': (time_to_min(settings.get('shs_special_break_start', '09:30')), time_to_min(settings.get('shs_special_break_end', '10:00'))),
    'SHS_SPECIAL_LUNCH': (time_to_min(settings.get('shs_special_lunch_start', '12:00')), time_to_min(settings.get('shs_special_lunch_end', '13:00')))
}

def get_section_day_config(sec, day):
    dept = sec.department
    spec_enabled = settings.get(f'{dept.lower()}_special_enabled') == 'yes'
    spec_days = settings.get(f'{dept.lower()}_special_days', '').split(',')
    is_special_day = spec_enabled and day in spec_days
    
    if sec.department == 'SHS':
        s_start = time_to_min(settings.get('shs_special_start' if is_special_day else 'shs_start', '07:30' if is_special_day else '07:00'))
        s_end = time_to_min(settings.get('shs_special_end' if is_special_day else 'shs_end', '15:30' if is_special_day else '17:00'))
        if is_special_day:
            breaks = [sh_breaks['SHS_SPECIAL'], sh_breaks['SHS_SPECIAL_LUNCH']]
        else:
            breaks = [sh_breaks['SHS_BREAK'], sh_breaks['SHS_LUNCH']]
    else:
        gl_clean = str(sec.grade_level).upper().replace('GRADE', '').strip()
        is_am_sec = settings.get(f'jhs_am_grade_{gl_clean}') in ['active', 'on']
        is_pm_sec = settings.get(f'jhs_pm_grade_{gl_clean}') in ['active', 'on']
        
        if is_pm_sec and not is_am_sec:
            s_start = time_to_min(settings.get('jhs_special_pm_start' if is_special_day else 'jhs_pm_start', '11:55' if is_special_day else '12:00'))
            s_end = time_to_min(settings.get('jhs_special_pm_end' if is_special_day else 'jhs_pm_end', '16:50' if is_special_day else '18:00'))
            breaks = [sh_breaks['JHS_PM_SPECIAL'] if is_special_day else sh_breaks['JHS_PM']]
        else:
            s_start = time_to_min(settings.get('jhs_special_am_start' if is_special_day else 'jhs_am_start', '07:00' if is_special_day else '06:00'))
            s_end = time_to_min(settings.get('jhs_special_am_end' if is_special_day else 'jhs_am_end', '11:55' if is_special_day else '12:00'))
            breaks = [sh_breaks['JHS_AM_SPECIAL'] if is_special_day else sh_breaks['JHS_AM']]
    return {'start': s_start, 'end': s_end, 'breaks': breaks, 'is_special': is_special_day}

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
