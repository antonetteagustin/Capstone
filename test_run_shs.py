from app import app
from scheduler import generate_schedule
from models import db

with app.app_context():
    print("Running SHS Schedule Generation...")
    try:
        def progress_callback(p, msg):
            if p % 10 == 0 or "[ERROR]" in msg or "Fail" in msg:
                print(f"[{p}%] {msg}")
                
        generate_schedule(phase='shs', progress_callback=progress_callback, diagnostic_mode=False)
        print("Done!")
    except Exception as e:
        print(f"Error: {e}")
        db.session.rollback()
