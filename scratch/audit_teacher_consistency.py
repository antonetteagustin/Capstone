import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import db, Schedule, Section, Subject, Teacher, ScheduleRun
from scheduler import generate_schedule

def run_consistency_audit():
    with app.app_context():
        # Generate schedule (this writes to DB)
        generate_schedule(phase='all', diagnostic_mode=False)
        
        # Query active schedules
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if not active_run:
            print("No active run found.")
            return
            
        schedules = Schedule.query.filter_by(run_id=active_run.id).all()
        
        print("TEACHER ASSIGNMENT CONSISTENCY AUDIT")
        print("="*80)
        
        def print_section_audit(sec_name, subject_target):
            sec = Section.query.filter_by(name=sec_name).first()
            if not sec:
                print(f"Section {sec_name} not found")
                return
                
            sub = Subject.query.filter_by(name=subject_target, department=sec.department).first()
            if not sub:
                # Handle possible grade level mapping
                sub_options = Subject.query.filter_by(name=subject_target).all()
                for s in sub_options:
                    if str(sec.grade_level) in str(s.grade_level):
                        sub = s
                        break
            
            if not sub:
                print(f"Subject {subject_target} not found for {sec_name}")
                return
                
            sec_slots = [s for s in schedules if s.section_id == sec.id and s.subject_id == sub.id]
            if not sec_slots:
                print(f"No slots found for {sec_name} - {subject_target} in DB")
                return
            
            print(f"\nSection: {sec_name} | Subject: {subject_target}")
            print(f"{'Day':<10} | {'Start':<10} | {'End':<10} | {'Teacher Assigned'}")
            print("-" * 60)
            
            teachers_seen = set()
            for s in sorted(sec_slots, key=lambda x: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'].index(x.day_of_week)):
                t_name = s.teacher.name if s.teacher else 'TBA'
                teachers_seen.add(t_name)
                print(f"{s.day_of_week:<10} | {s.start_time:<10} | {s.end_time:<10} | {t_name}")
                
            print("-" * 60)
            if len(teachers_seen) > 1:
                print(f"FAILED: Multiple teachers assigned to same subject ({', '.join(teachers_seen)})")
            else:
                print(f"PASSED: Single teacher assigned ({list(teachers_seen)[0]})")

        print_section_audit("J1", "English")
        print_section_audit("S1", "OralCom")

if __name__ == '__main__':
    run_consistency_audit()
