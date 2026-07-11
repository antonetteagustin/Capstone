from app import app
from scheduler import generate_schedule
import json

app.app_context().push()

print("Executing Generate Schedule...")
success, duration, conflicts, reason, diag_report = generate_schedule(
    phase='all', mode='RUN', diagnostic_mode=True, commit=False
)

trace = diag_report.get('trace', [])
sections_processed = diag_report.get('performance', {}).get('sections_processed', 0)

failed_sections = set(f.get('section') for f in trace if f.get('section'))
total_failed = len(failed_sections)
total_success = sections_processed - total_failed

print(f"--- RUNTIME SUMMARY ---")
print(f"Total sections processed: {sections_processed}")
print(f"Successfully scheduled sections: {total_success}")
print(f"Failed sections: {total_failed}")

# We need to figure out placed vs unplaced subjects.
# But trace has the failures.
print(f"Total subjects placed: Unknown without db commit, but failures indicate unplaced.")
print(f"Total subjects unplaced: {len(trace)}")

print("\n--- FAILED SECTIONS ---")
for f in trace:
    print(f"Section: {f.get('section')} ({f.get('grade')}, {f.get('dept')})")
    print(f"Reason: {f.get('reason_code')} - {f.get('reason_raw')}")
    print(f"Unscheduled subject: {f.get('subject')} (Needs: {f.get('needs_mins')} mins, Avail: {f.get('avail_mins')} mins)")
    print("---")

print("\n--- DUMP ---")
print("current_failed (trace):")
print(json.dumps(trace, indent=2))
