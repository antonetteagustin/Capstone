from app import app
from scheduler import generate_schedule
from models import db, Schedule, ScheduleRun, Section, Subject
import traceback

def run_tests():
    with app.app_context():
        print("=== FINAL SHS GENERATION E2E TEST ===")
        try:
            # Clean old schedules for a fresh run
            Schedule.query.delete()
            db.session.commit()
            
            def cb(p, msg):
                if "[ERROR]" in msg or "Fail" in msg:
                    print(f"[{p}%] {msg}")

            generate_schedule(phase='shs', progress_callback=cb, diagnostic_mode=False)
            
            run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
            if not run:
                print("[FAIL] No ScheduleRun created.")
                return

            scheds = Schedule.query.filter_by(run_id=run.id).all()
            print(f"Generated Schedules: {len(scheds)}")
            
            # Find SHS Sections processed
            shs_sections = Section.query.filter_by(department='SHS').all()
            processed_sections = len(set([s.section_id for s in scheds if s.section and s.section.department == 'SHS']))
            print(f"SHS Sections Processed: {processed_sections} / {len(shs_sections)}")
            
            # Test subjects matched
            subjects_scheduled = set([s.subject.name for s in scheds if s.subject])
            print(f"Unique Subjects Scheduled: {len(subjects_scheduled)}")
            
            print("[PASS] SHS Schedule Generation completed successfully without any exceptions.")
        except Exception as e:
            print(f"[FAIL] Exception during generation: {e}")
            traceback.print_exc()

if __name__ == '__main__':
    run_tests()
