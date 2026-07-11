import unittest
from app import app, db
from models import Teacher, Subject, Section, Classroom, Schedule, ScheduleRun
from scheduler import generate_schedule

class TestFreshDatasetDiagnostics(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.client = self.app.test_client()

    def tearDown(self):
        self.app_context.pop()

    def test_fresh_dataset_diagnostics_crash(self):
        # 1. Delete all
        Teacher.query.delete()
        Subject.query.delete()
        Section.query.delete()
        Classroom.query.delete()
        db.session.commit()

        # 2. Add fresh dataset
        t1 = Teacher(name="New Teacher", grade_levels="7,8", department="JHS", subjects="New Sub")
        db.session.add(t1)
        s1 = Subject(name="New Sub", duration_mins=60, meetings_per_week=5, grade_level="7-10", department="JHS")
        db.session.add(s1)
        sec1 = Section(name="New Sec", department="JHS", grade_level="7")
        db.session.add(sec1)
        c1 = Classroom(name="New Room")
        db.session.add(c1)
        db.session.commit()

        # 3. Run diagnostics explicitly - SHOULD NOT CRASH
        try:
            success, duration, conflicts, reason, diag_report = generate_schedule(
                phase='all',
                commit=False,
                mode='PRECHECK'
            )
        except Exception as e:
            self.fail(f"generate_schedule PRECHECK crashed with exception: {e}")

if __name__ == '__main__':
    unittest.main()
