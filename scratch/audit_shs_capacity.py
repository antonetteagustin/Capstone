import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Setting, Section, Schedule, db
from scheduler import generate_schedule

def get_friday_stats(sec_id):
    scheds = Schedule.query.filter_by(section_id=sec_id, day_of_week='Friday').order_by(Schedule.start_time).all()
    total_mins = 0
    subs = []
    for s in scheds:
        # e.g., start_time="07:00", end_time="07:40"
        h1, m1 = map(int, s.start_time.split(':'))
        h2, m2 = map(int, s.end_time.split(':'))
        dur = (h2*60+m2) - (h1*60+m1)
        total_mins += dur
        subs.append((s.subject.name, dur))
    return total_mins, subs

def run_investigation():
    with app.app_context():
        j1 = Section.query.filter_by(department='JHS', name='J1').first()
        
        print("=== BEFORE SPECIAL MODE ===")
        # Disable Special Mode
        s = Setting.query.filter_by(key='jhs_special_enabled').first()
        s.value = 'no'
        db.session.commit()
        
        db.session.query(Schedule).delete()
        db.session.commit()
        generate_schedule(phase='jhs', commit=True)
        
        mins_before, subs_before = get_friday_stats(j1.id)
        print(f"Total Minutes: {mins_before}")
        print(f"Subjects: {subs_before}")
        
        print("\n=== AFTER SPECIAL MODE ===")
        # Enable Special Mode
        s.value = 'yes'
        db.session.commit()
        
        db.session.query(Schedule).delete()
        db.session.commit()
        generate_schedule(phase='jhs', commit=True)
        
        mins_after, subs_after = get_friday_stats(j1.id)
        print(f"Total Minutes: {mins_after}")
        print(f"Subjects: {subs_after}")
        
        print("\n=== COMPARISON ===")
        print(f"Mins Difference: {mins_after - mins_before}")
        print(f"Subject Count Before: {len(subs_before)}")
        print(f"Subject Count After: {len(subs_after)}")

if __name__ == '__main__':
    run_investigation()
