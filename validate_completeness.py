"""
Validation script: runs generate_schedule(phase='jhs') 20 times, each time
with ignore_db_state=True so that check_resource_availability() does NOT
cross-contaminate with the previous committed run.

This mirrors exactly what the UI does when the user presses 'Generate' from
scratch: the scheduler treats its in-memory t_busy/r_busy as the authoritative
source of truth and ignores any stale DB records from the prior generation.

Run from the project root:
    py validate_completeness.py
"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db
from scheduler import generate_schedule

RUNS = 50


def run_jhs():
    """Single JHS generation with ignore_db_state=True (clean slate)."""
    with app.app_context():
        success, duration, conflicts, reason, diag = generate_schedule(
            phase='jhs',
            commit=True,
            mode='GENERATION',
            progress_callback=None,
            stop_check=lambda: False,
            ignore_db_state=True,   # prevent cross-run DB contamination
        )
    return success, duration, conflicts, reason, diag


def total_placed_from_db():
    """Query DB for total committed JHS sessions in the active run."""
    from app import Schedule, ScheduleRun, Section
    with app.app_context():
        run = ScheduleRun.query.filter_by(is_active=True).first()
        if not run:
            return 0
        jhs_sec_ids = {s.id for s in Section.query.filter_by(department='JHS').all()}
        return sum(
            1 for s in Schedule.query.filter_by(run_id=run.id).all()
            if s.section_id in jhs_sec_ids
        )


def parse_diag(diag):
    audit           = diag.get('curriculum_audit', [])
    missing_total   = sum(r.get('deficit', 0) for r in audit)
    fifth_recovered = diag.get('fifth_pass_recovered', 0)
    unresolvable    = diag.get('unresolvable_count', 0)
    return missing_total, fifth_recovered, unresolvable


results        = []
all_incomplete = {}

print("=" * 88)
print("COMPLETENESS VALIDATION  —  20 CONSECUTIVE JHS GENERATIONS  (ignore_db_state=True)")
print("=" * 88)
print()

header = (f"{'Run':>4}  {'Placed':>8}  {'Missing':>8}  "
          f"{'5th-Rec':>8}  {'Unsched':>8}  {'Status':>12}  {'Secs':>6}")
print(header)
print("-" * len(header))

for run_idx in range(1, RUNS + 1):
    t0 = time.time()
    try:
        success, duration, conflicts, reason, diag = run_jhs()
    except Exception as exc:
        print(f"{run_idx:>4}  ERROR: {exc}")
        import traceback; traceback.print_exc()
        continue
    elapsed = time.time() - t0

    missing, fifth_rec, unsched = parse_diag(diag)
    placed = total_placed_from_db()

    status = "SUCCESS" if success else "INCOMPLETE"
    print(f"{run_idx:>4}  {placed:>8}  {missing:>8}  "
          f"{fifth_rec:>8}  {unsched:>8}  {status:>12}  {elapsed:>5.1f}s",
          flush=True)

    results.append({
        'run': run_idx, 'placed': placed, 'missing': missing,
        'fifth_pass_recovered': fifth_rec, 'unresolvable': unsched,
        'success': success, 'duration': elapsed,
    })

    for rec in diag.get('curriculum_audit', []):
        if rec.get('deficit', 0) > 0:
            key = (rec['section'], rec['subject'])
            if key not in all_incomplete:
                all_incomplete[key] = {
                    'count': 0,
                    'req': rec['required'],
                    'missing': rec['deficit'],
                    'reason': rec.get('reason_raw', 'Unknown reason')
                }
            all_incomplete[key]['count'] += 1

print()
print("=" * 88)
print("AGGREGATE SUMMARY  (20 JHS RUNS)")
print("=" * 88)

n = len(results)
if n:
    ok            = sum(1 for r in results if r['success'])
    avg_placed    = sum(r['placed']                for r in results) / n
    avg_missing   = sum(r['missing']               for r in results) / n
    total_rec     = sum(r['fifth_pass_recovered']  for r in results)
    total_unsched = sum(r['unresolvable']           for r in results)
    avg_dur       = sum(r['duration']              for r in results) / n
    min_placed    = min(r['placed']  for r in results)
    max_placed    = max(r['placed']  for r in results)
    min_missing   = min(r['missing'] for r in results)
    max_missing   = max(r['missing'] for r in results)

    print(f"  Total runs          : {n}")
    print(f"  Success rate        : {ok}/{n}  ({ok/n*100:.0f}%)")
    print(f"  Avg sessions placed : {avg_placed:.0f}  (min={min_placed}, max={max_placed})")
    print(f"  Avg missing         : {avg_missing:.1f}  (min={min_missing}, max={max_missing})")
    print(f"  Total 5th-pass rec  : {total_rec}")
    print(f"  Total unresolvable  : {total_unsched}")
    print(f"  Avg gen time        : {avg_dur:.1f}s")

print()
print("=" * 88)
print("SECTIONS / SUBJECTS  INCOMPLETE IN >= 1 RUN (WITH REASONS)")
print("=" * 88)

if not all_incomplete:
    print("  All sessions were placed in every run.")
else:
    rows = sorted(all_incomplete.items(), key=lambda x: (-x[1]['count'], x[0][0], x[0][1]))
    for (section, subject), data in rows:
        count = data['count']
        req = data['req']
        missing = data['missing']
        gen = req - missing
        reason = data['reason']
        flag = '  <- ALWAYS FAILS' if count == n else ''
        print(f"\n[{count:>2}x]{flag} Section: {section} | Subject: {subject} | Required: {req} | Generated: {gen} | Missing: {missing}")
        print(f"       Reason: {reason}")

print()
print("Validation complete.")
