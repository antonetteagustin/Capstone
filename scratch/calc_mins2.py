import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Subject, Section

def time_to_min(t_str):
    if not isinstance(t_str, str): return t_str
    try:
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
    except:
        return 0

def get_section_day_config(sec, day):
    import sqlite3
    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("SELECT key, value FROM setting")
    settings_dict = dict(c.fetchall())
    conn.close()

    shift_val = getattr(sec, 'shift', None) or 'Morning'
    
    if sec.department == 'JHS':
        am_s = settings_dict.get('jhs_am_start', '07:00')
        am_e = settings_dict.get('jhs_am_end', '12:00')
        pm_s = settings_dict.get('jhs_pm_start', '12:30')
        pm_e = settings_dict.get('jhs_pm_end', '17:30')
        wd_s = settings_dict.get('jhs_wd_start', '07:00')
        wd_e = settings_dict.get('jhs_wd_end', '16:00')
        shift_type = settings_dict.get('jhs_shift_type', 'Single')

        rec_brk = settings_dict.get('jhs_recess_time', '09:30-09:50')
        lunch_brk = settings_dict.get('jhs_lunch_time', '12:00-13:00')

        if shift_type == 'Double':
            if shift_val == 'Morning':
                b1, b2 = rec_brk.split('-')
                return {'start': am_s, 'end': am_e, 'breaks': [(b1, b2)], 'is_special': False, 'spec_dur': None}
            elif shift_val == 'Afternoon':
                b1, b2 = lunch_brk.split('-')
                return {'start': pm_s, 'end': pm_e, 'breaks': [(b1, b2)], 'is_special': False, 'spec_dur': None}
        else:
            breaks = []
            if rec_brk and '-' in rec_brk:
                b1, b2 = rec_brk.split('-')
                breaks.append((b1, b2))
            if lunch_brk and '-' in lunch_brk:
                b1, b2 = lunch_brk.split('-')
                breaks.append((b1, b2))
            return {'start': wd_s, 'end': wd_e, 'breaks': breaks, 'is_special': False, 'spec_dur': None}
    return {'start': '07:00', 'end': '16:00', 'breaks': [], 'is_special': False, 'spec_dur': None}

with app.app_context():
    sec = Section.query.filter_by(name='J6').first()
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    total_avail_mins = 0
    print("--- J6 Availability ---")
    for day in days:
        cfg = get_section_day_config(sec, day)
        s_m = time_to_min(cfg['start'])
        e_m = time_to_min(cfg['end'])
        d_m = e_m - s_m
        for b in cfg['breaks']:
            d_m -= (time_to_min(b[1]) - time_to_min(b[0]))
        total_avail_mins += d_m
        print(f"{day}: {cfg['start']} to {cfg['end']} Breaks: {cfg['breaks']} -> Mins: {d_m}")
    
    print(f"Total Available Mins (weekly): {total_avail_mins}")

    jhs_subs = Subject.query.filter_by(department='JHS').all()
    req_mins = 0
    print("\n--- Required Subjects for Grade 7 ---")
    for sub in jhs_subs:
        if sub.grade_level and '7' in sub.grade_level.split(','):
            rm = sub.duration_mins * sub.meetings_per_week
            req_mins += rm
            print(f"{sub.name}: {sub.duration_mins}m x {sub.meetings_per_week} = {rm}m")
            
    print(f"Total Required Mins: {req_mins}")
