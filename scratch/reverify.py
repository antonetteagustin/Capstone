import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Subject
import sqlite3

def time_to_min(t_str):
    if not isinstance(t_str, str): return t_str
    try:
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
    except:
        return 0

with app.app_context():
    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("SELECT key, value FROM setting")
    settings = dict(c.fetchall())
    conn.close()

    print("--- 1. CONFIRM ACTUAL VALUES FROM DB ---")
    keys = [
        'jhs_am_start', 'jhs_am_end', 
        'jhs_special_am_start', 'jhs_special_am_end',
        'jhs_am_break_start', 'jhs_am_break_end',
        'jhs_am_special_break_start', 'jhs_am_special_break_end',
        'jhs_special_enabled', 'jhs_special_days', 
        'jhs_special_duration', 'jhs_special_position', 'jhs_special_extra_subject'
    ]
    for k in keys:
        print(f"{k}: {settings.get(k)}")

    print("\n--- 4. EXACT MEETINGS_PER_WEEK FOR EVERY GRADE 7 SUBJECT ---")
    jhs_subs = Subject.query.filter_by(department='JHS').all()
    req_mins = 0
    total_meetings = 0
    g7_subs = []
    for sub in jhs_subs:
        if sub.grade_level and '7' in sub.grade_level.split(','):
            rm = sub.duration_mins * sub.meetings_per_week
            req_mins += rm
            total_meetings += sub.meetings_per_week
            g7_subs.append(sub)
            print(f"{sub.name}: {sub.meetings_per_week} meetings/wk (Duration: {sub.duration_mins}m) = {rm}m")
    
    print(f"Total Grade 7 meetings required: {total_meetings} meetings ({req_mins} mins)")
    
    # Check Homeroom
    hr = Subject.query.filter_by(name='Homeroom').first()
    if hr:
        print(f"Homeroom: Meetings={hr.meetings_per_week}, Duration={hr.duration_mins}m")
    else:
        print("Homeroom subject not found in DB.")

    print("\n--- 5. CAPACITY COMPUTATIONS ---")
    am_s = time_to_min(settings.get('jhs_am_start'))
    am_e = time_to_min(settings.get('jhs_am_end'))
    am_brk_s = time_to_min(settings.get('jhs_am_break_start'))
    am_brk_e = time_to_min(settings.get('jhs_am_break_end'))
    
    sp_am_s = time_to_min(settings.get('jhs_special_am_start'))
    sp_am_e = time_to_min(settings.get('jhs_special_am_end'))
    sp_am_brk_s = time_to_min(settings.get('jhs_am_special_break_start'))
    sp_am_brk_e = time_to_min(settings.get('jhs_am_special_break_end'))
    sp_dur = int(settings.get('jhs_special_duration', '40'))

    # Mon-Thu Capacity
    mth_dur = am_e - am_s
    mth_brk = am_brk_e - am_brk_s
    mth_eff = mth_dur - mth_brk
    print(f"Mon-Thu (each day): Shift={mth_dur}m, Break={mth_brk}m, Effective={mth_eff}m")
    print(f"Mon-Thu total effective capacity: 4 * {mth_eff} = {4 * mth_eff}m")
    
    # Friday Capacity
    fri_dur = sp_am_e - sp_am_s
    fri_brk = sp_am_brk_e - sp_am_brk_s
    fri_eff = fri_dur - fri_brk
    print(f"Friday: Shift={fri_dur}m, Break={fri_brk}m, Effective={fri_eff}m")
    
    total_theory = (4 * mth_dur) + fri_dur
    total_eff = (4 * mth_eff) + fri_eff
    print(f"\nTheoretical Weekly Capacity (incl breaks): {total_theory}m")
    print(f"Effective Weekly Capacity (excl breaks): {total_eff}m")
    
    # Homeroom effect
    print(f"Homeroom consumes {sp_dur}m on Friday.")
    eff_after_hr = total_eff - sp_dur
    print(f"Effective Capacity after Homeroom: {eff_after_hr}m")

