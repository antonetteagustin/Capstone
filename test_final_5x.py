import sys
import json
from app import app
import scheduler

app.app_context().push()

runs = 5
results = []
s8_determinism = set()

print(f"Starting {runs} consecutive generation runs...")

for i in range(runs):
    # Reset internal states if any
    if hasattr(scheduler, '_shift_track'):
        scheduler._shift_track = {}
    
    success, duration, failed_count, status_str, diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)
    
    trace = diag.get('trace', [])
    real_fails = [f for f in trace if f.get('reason_code') != 'OVERCAPACITY_WARNING']
    
    perf = diag.get('performance', {})
    total = perf.get('sections_processed', 51)
    
    s8_fails = [f for f in real_fails if f.get('section') == 'S8']
    j34_fails = [f for f in real_fails if f.get('section') == 'J34']
    
    results.append({
        'run': i+1,
        'total': total,
        'failed': failed_count,
        'success_rate': ((total - failed_count) / total) * 100,
        's8_fails': len(s8_fails),
        'j34_fails': len(j34_fails),
        'fails': real_fails
    })
    s8_determinism.add(len(s8_fails))

print("\\n--- VALIDATION RESULTS ---")
for r in results:
    print(f"Run {r['run']}: {r['success_rate']:.1f}% Success | Fails: {r['failed']} | S8 Fails: {r['s8_fails']} | J34 Fails: {r['j34_fails']}")

print("\\n--- DETAILED FAILURES (ACROSS ALL RUNS) ---")
all_failures = {}
for r in results:
    for f in r['fails']:
        key = f"{f.get('section')}-{f.get('day')}-{f.get('subject')}"
        all_failures[key] = f

if not all_failures:
    print("Zero failures! System is perfectly stable.")
else:
    for k, f in all_failures.items():
        print(f"[{f.get('section')}] {f.get('subject')} on {f.get('day')} -> {f.get('reason_code')}")

print("\\n--- STABILITY CHECK ---")
print(f"1. Determinism (S8 identical behavior): {'PASS' if len(s8_determinism) == 1 else 'FAIL'}")
print(f"2. Teacher safety (No J34 Friday saturation): {'PASS' if all(r['j34_fails'] == 0 for r in results) else 'FAIL'}")
print(f"3. System success rate >= 98%: {'PASS' if all(r['success_rate'] >= 98.0 for r in results) else 'FAIL'}")

# Calculate final verdict
success_rates = [r['success_rate'] for r in results]
avg_success = sum(success_rates) / len(success_rates)
if avg_success == 100.0:
    print("\\nFINAL VERDICT: PRODUCTION READY")
elif avg_success >= 98.0 and len(s8_determinism) == 1:
    print("\\nFINAL VERDICT: STABLE WITH EDGE CASES")
else:
    print("\\nFINAL VERDICT: NOT STABLE")
