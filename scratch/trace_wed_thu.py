import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Section, Subject, Teacher
import scheduler

original_solve_day_sequence = scheduler.solve_day_sequence

def hooked_solve_day_sequence(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics=None, soft_tolerances=None, best_partial=None, current_path=None, teacher_global_demand=None):
    if sec.name == 'J34' and day == 'Friday':
        # Print busy arrays for Wednesday and Thursday for the relevant teachers
        for t in ['SixtyTwo', 'SixtyThree', 'SixtyFour']:
            teacher_obj = Teacher.query.filter_by(name=t).first()
            if teacher_obj and teacher_obj.id in t_busy:
                print(f"Teacher {t} busy Wed: {t_busy[teacher_obj.id].get('Wednesday', set())}")
                print(f"Teacher {t} busy Thu: {t_busy[teacher_obj.id].get('Thursday', set())}")
                
    return original_solve_day_sequence(sec, day, cursor, remaining_subs, t_busy, r_busy, cfg, sub_to_teachers, start_time, diagnostics, soft_tolerances, best_partial, current_path, teacher_global_demand)

scheduler.solve_day_sequence = hooked_solve_day_sequence

def run_trace():
    with app.app_context():
        print("Extracting Wednesday/Thursday busy schedules for J34 Values Education candidates...")
        scheduler.generate_schedule(phase='jhs', diagnostic_mode=True, commit=False)

if __name__ == '__main__':
    run_trace()
