import traceback
from app import app, db
from models import Teacher, Subject, Section, Classroom, Schedule, ScheduleRun, ActivityLog

def reproduce():
    with app.app_context():
        # User deletes all Teachers, Subjects, Sections, and Classrooms
        Teacher.query.delete()
        Subject.query.delete()
        Section.query.delete()
        Classroom.query.delete()
        db.session.commit()
        print("Deleted all.")

        # User imports/adds a completely new dataset
        t1 = Teacher(name="New Teacher", grade_levels="7,8", department="JHS", subjects="New Sub")
        db.session.add(t1)
        s1 = Subject(name="New Sub", duration_mins=60, meetings_per_week=5, grade_level="7-10", department="JHS")
        db.session.add(s1)
        sec1 = Section(name="New Sec", department="JHS", grade_level="7")
        db.session.add(sec1)
        c1 = Classroom(name="New Room")
        db.session.add(c1)
        db.session.commit()
        print("Added new dataset.")

        # Dataset Diagnostics fails
        from scheduler import generate_schedule
        try:
            generate_schedule(phase='all', commit=False, mode='PRECHECK')
            print("Did not crash!")
        except Exception as e:
            print("CRASHED!")
            traceback.print_exc()

if __name__ == '__main__':
    reproduce()
