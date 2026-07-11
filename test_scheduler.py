import time
from app import app, db
from scheduler import generate_schedule
from models import ScheduleRun, TLEBatch, Schedule

def progress(pct, msg):
    print(f"[{pct}%] {msg}")

def test():
    with app.app_context():
        print("Running schedule generation...")
        start_t = time.time()
        res = generate_schedule(progress_callback=progress, retries=2)
        print(f"Finished in {time.time()-start_t:.2f}s")
            
        print("Generation successful. Verifying TLE batches...")
        
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if not active_run:
            print("No active run found!")
            return
            
        run_id = active_run.id
        batches = TLEBatch.query.all()
        for batch in batches:
            print(f"\n--- Batch {batch.name} (Grade {batch.grade_level}) ---")
            
            # Find the schedule for this batch
            schedules = Schedule.query.filter_by(run_id=run_id, batch_id=batch.id).all()
            if not schedules:
                print("  No schedules found for this batch.")
                continue
                
            # Group by day/time to see what is running at the exact same time
            time_slots = {}
            for sch in schedules:
                key = f"{sch.day_of_week} {sch.start_time}-{sch.end_time}"
                time_slots.setdefault(key, []).append(sch)
                
            for slot, schs in sorted(time_slots.items()):
                print(f"  {slot}:")
                for s in schs:
                    t_name = s.teacher.name if s.teacher else "TBA"
                    r_name = s.room.name if s.room else "TBA"
                    print(f"    {s.subject.name} - {t_name} - {r_name}")

if __name__ == "__main__":
    test()
