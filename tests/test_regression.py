"""
test_regression.py
==================
Regression protection layer for the scheduling engine.
Runs a full generation pass and asserts against the established stable baseline
(0 conflicts, <5s runtime, high first-pass yield).
"""

import time
import sys
import os

# Add parent directory to path so we can import app modules
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import app
from scheduler import generate_schedule

def run_regression_suite():
    print("=== SCHEDULER REGRESSION SUITE ===")
    print("Starting generation (Phase: all)...")
    
    with app.app_context():
        # Empty callbacks
        def progress_cb(p, m): pass
        def stop_check(): return False
        
        t0 = time.time()
        success, duration, conflicts, reason, report = generate_schedule(
            phase='all',
            progress_callback=progress_cb,
            stop_check=stop_check
        )
        t1 = time.time()
        
        perf = report.get('performance', {})
        
        print("\n--- RESULTS ---")
        print(f"Conflicts:        {conflicts}")
        print(f"Total Duration:   {duration}s (Raw: {round(t1 - t0, 3)}s)")
        print(f"First-Pass Yield: {perf.get('first_pass_yield_pct', 'N/A')}%")
        print(f"Retry Recovery:   {perf.get('retry_recovery_rate_pct', 'N/A')}%")
        print(f"Speed/Section:    {perf.get('solver_time_per_section_ms', 'N/A')}ms")
        
        # --- ASSERTIONS ---
        errors = []
        
        # 1. 0 Conflicts Baseline
        if conflicts != 0:
            errors.append(f"Regression: Expected 0 conflicts, got {conflicts}.")
            
        # 2. Performance Baseline
        if duration > 5.0:
            errors.append(f"Regression: Performance degraded. Expected < 5.0s, got {duration}s.")
            
        # 3. First-Pass Yield Baseline
        fp_yield = perf.get('first_pass_yield_pct', 0)
        if fp_yield < 95.0:
            errors.append(f"Regression: First-pass yield dropped. Expected >= 95%, got {fp_yield}%.")
            
        if errors:
            print("\n[FAIL] REGRESSION DETECTED!")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)
        else:
            print("\n[SUCCESS] All regression checks passed. Baseline maintained.")
            sys.exit(0)

if __name__ == '__main__':
    run_regression_suite()
