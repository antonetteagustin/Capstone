import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, ScheduleRun, Schedule
from scheduler import generate_schedule

def get_active_runs():
    return ScheduleRun.query.filter_by(is_active=True).count()

def get_session_counts():
    run = ScheduleRun.query.filter_by(is_active=True).first()
    if not run: return 0
    return Schedule.query.filter_by(run_id=run.id).count()

def run_gen(phase):
    print(f"\n--- GENERATING {phase.upper()} ---")
    generate_schedule(phase=phase, commit=True, mode='GENERATION', ignore_db_state=False, stop_check=lambda: False)
    runs = get_active_runs()
    sessions = get_session_counts()
    print(f"[{phase.upper()}] Active Runs in DB: {runs} | Total Placed Sessions in Active Run: {sessions}")
    return sessions

with app.app_context():
    print("Clearing initial DB state...")
    ScheduleRun.query.update({ScheduleRun.is_active: False})
    db.session.commit()
    
    print("\nTEST 1-3: Generate JHS repeatedly without reset")
    run_gen('jhs')
    run_gen('jhs')
    run_gen('jhs')
    
    print("\nTEST 4: Generate All repeatedly without reset")
    run_gen('all')
    run_gen('all')
    
    print("\nTEST 5: Generate JHS -> SHS sequence")
    run_gen('jhs')
    run_gen('shs')
    
    print("\nTEST 6: Generate All -> All sequence")
    run_gen('all')
    run_gen('all')
    
    print("\nAll DB persistence tests completed successfully.")
