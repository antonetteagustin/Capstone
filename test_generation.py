from app import app
from scheduler import generate_schedule
import time

def test_gen():
    with app.app_context():
        print("Triggering Schedule Generation with new sample data...")
        start = time.time()
        try:
            success, duration, conflicts, reason, diagnostic_report = generate_schedule(phase='JHS')
        except Exception as e:
            print("Crash", e)
            return
        end = time.time()
        
        print(f"\nGeneration Result:")
        print(f"Success: {success}")
        print(f"Conflicts: {conflicts}")
        print(f"Duration: {duration}s")
        print(f"Total Time: {end - start:.2f}s")
        
        import json
        with open('rca_dump.json', 'w') as f:
            json.dump(diagnostic_report, f, indent=4)
        
        if success:
            print("\nPERFECT: All teachers and sections scheduled without conflicts!")
        else:
            print(f"\nWARNING: Found {conflicts} conflicts. Check logs in Admin Dashboard.")

if __name__ == "__main__":
    test_gen()
