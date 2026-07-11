import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Subject

with app.app_context():
    import sqlite3
    
    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("SELECT key, value FROM settings")
    settings = dict(c.fetchall())
    conn.close()
    
    print("JHS Shift Type:", settings.get('jhs_shift_type'))
    print("JHS AM Start:", settings.get('jhs_am_start'))
    print("JHS AM End:", settings.get('jhs_am_end'))
    print("JHS PM Start:", settings.get('jhs_pm_start'))
    print("JHS PM End:", settings.get('jhs_pm_end'))
    print("JHS WD Start:", settings.get('jhs_wd_start'))
    print("JHS WD End:", settings.get('jhs_wd_end'))
    
    jhs_subs = Subject.query.filter_by(department='JHS').all()
    req_mins = 0
    print("Required subjects for Grade 7:")
    for sub in jhs_subs:
        if sub.grade_level and '7' in sub.grade_level.split(','):
            rm = sub.duration_mins * sub.meetings_per_week
            req_mins += rm
            print(f" - {sub.name}: {sub.duration_mins}m x {sub.meetings_per_week} = {rm}m")
            
    print(f"Total required mins per week for Grade 7: {req_mins}")
