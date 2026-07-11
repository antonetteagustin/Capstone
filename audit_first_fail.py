from app import app
from scheduler import generate_schedule
import json

app.app_context().push()

success, duration, conflicts, reason, diag_report = generate_schedule(
    phase='all', mode='RUN', diagnostic_mode=True, commit=False
)

trace = diag_report.get('trace', [])

# Find first section that has a NON-OVERCAPACITY warning, since OVERCAPACITY_WARNING isn't a placement failure
real_failures = [f for f in trace if f.get('reason_code') != 'OVERCAPACITY_WARNING']

print("--- RUNTIME SUMMARY ---")
print(f"Total sections processed: {diag_report.get('performance', {}).get('sections_processed', 0)}")
failed_sections = set(f.get('section') for f in trace if f.get('section'))
print(f"Failed sections: {len(failed_sections)}")
print(f"Total subjects unplaced: {len(real_failures)}")

print("\n--- FIRST REAL FAILURE ---")
if real_failures:
    first_fail = real_failures[0]
    sec_name = first_fail.get('section')
    print(json.dumps(first_fail, indent=2))
    
    # We need the schedule timeline for this section
    print("\n--- TIMELINE ---")
    print(f"Timeline cannot be directly pulled from diag_report because schedule isn't returned directly, but wait, it is if we hook it.")
else:
    print("NO REAL FAILURES! All failures are OVERCAPACITY_WARNING.")
