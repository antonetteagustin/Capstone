import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Schedule, Section, Subject

def run_audit():
    with app.app_context():
        print("=== FRIDAY SPECIAL MODE AUDIT ===")
        
        from scheduler import generate_schedule
        from models import db
        print("Clearing database schedules...")
        db.session.query(Schedule).delete()
        db.session.commit()
        print("Generating new schedule...")
        generate_schedule(phase='jhs', commit=True)
        jhs_sec = Section.query.filter_by(department='JHS', name='J1').first()
        jhs_sched = Schedule.query.filter_by(section_id=jhs_sec.id, day_of_week='Friday').order_by(Schedule.start_time).all()
        
        print(f"\n--- JHS AM Friday Schedule ({jhs_sec.name}) ---")
        for i, s in enumerate(jhs_sched):
            print(f"Slot {i}: Subject={s.subject.name}, Time={s.start_time}-{s.end_time}, Teacher={s.teacher.name if s.teacher else 'None'}")
            
        jhs_pm_sec = Section.query.filter_by(department='JHS', name='J33').first()
        jhs_pm_sched = Schedule.query.filter_by(section_id=jhs_pm_sec.id, day_of_week='Friday').order_by(Schedule.start_time).all()
        
        print(f"\n--- JHS PM Friday Schedule ({jhs_pm_sec.name}) ---")
        for i, s in enumerate(jhs_pm_sched):
            print(f"Slot {i}: Subject={s.subject.name}, Time={s.start_time}-{s.end_time}, Teacher={s.teacher.name if s.teacher else 'None'}")
            
        # 2. Get an SHS Friday Schedule
        print("Generating new SHS schedule...")
        generate_schedule(phase='shs', commit=True)
        
        shs_sec = Section.query.filter_by(department='SHS').first()
        if shs_sec:
            shs_sched = Schedule.query.filter_by(section_id=shs_sec.id, day_of_week='Friday').order_by(Schedule.start_time).all()
            print(f"\n--- SHS Friday Schedule ({shs_sec.name}) ---")
            for i, s in enumerate(shs_sched):
                print(f"Slot {i}: Subject={s.subject.name}, Time={s.start_time}-{s.end_time}, Teacher={s.teacher.name if s.teacher else 'None'}")

if __name__ == '__main__':
    run_audit()
