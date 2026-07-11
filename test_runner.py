import sys
import os

with open('scheduler.py', 'r') as f:
    code = f.read()

# Replace OVERCAPACITY_WARNING append
code = code.replace("current_failed.append({", "if False: current_failed.append({")

with open('scheduler_patched.py', 'w') as f:
    f.write(code)

sys.path.insert(0, os.getcwd())
import scheduler_patched

from app import app
app.app_context().push()

s,d,c,r,diag = scheduler_patched.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)

trace = diag.get('trace', [])
print(f"Total Sections Processed: {diag.get('performance', {}).get('sections_processed', 0)}")
failed_sections = set(f.get('section') for f in trace if f.get('section'))
print(f"Failed sections (no overcapacity): {len(failed_sections)}")
print(f"Total subjects unplaced: {len(trace)}")

if trace:
    print("\n--- FIRST REAL FAILURE ---")
    print(trace[0])
else:
    print("ALL SECTIONS SUCCESSFULLY GENERATED!")
