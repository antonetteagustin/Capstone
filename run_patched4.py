from app import app
from scheduler_patched4 import generate_schedule
with app.app_context():
    try:
        generate_schedule(force_all=True)
    except Exception as e:
        print("Error:", e)
