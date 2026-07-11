import os
import sys

# Ensure we are in the correct directory
sys.path.insert(0, r"c:\Users\82XM011NPH\Downloads\June 26")

from app import app, db, get_missing_fields
import app as app_module

# Mock get_missing_fields to bypass adviser check so we have valid sections
orig_gmf = app_module.get_missing_fields

def mock_gmf(obj):
    res = orig_gmf(obj)
    if isinstance(res, str) and "Adviser" in res:
        parts = [p.strip() for p in res.split(",")]
        parts = [p for p in parts if p != "Adviser"]
        return ", ".join(parts) if parts else ""
    return res

app_module.get_missing_fields = mock_gmf

from scheduler_diag_1 import generate_schedule as generate_schedule_1

with app.app_context():
    print("=== STARTING DIAGNOSTIC 1 (ORIGINAL INDENTATION) ===")
    import scheduler_diag_1
    scheduler_diag_1.diag_1_exec_count = 0
    scheduler_diag_1.diag_1_swaps = 0
    scheduler_diag_1.diag_1_sections = []
    
    # Run the generator
    stats = generate_schedule_1(phase='jhs', diagnostic_mode=True, ignore_db_state=True)
    
    print("\n--- RESULTS DIAGNOSTIC 1 ---")
    print(f"Total Execution Count of GLOBAL REBALANCING PASS: {scheduler_diag_1.diag_1_exec_count}")
    print(f"Sections processed by PASS: {scheduler_diag_1.diag_1_sections}")
    print(f"Total Swaps Performed: {scheduler_diag_1.diag_1_swaps}")
    
    if isinstance(stats, tuple) and len(stats) >= 3:
        fails = stats[2]
        status = stats[3] if len(stats) > 3 else "Unknown"
        print(f"Missing subjects / Conflicts count: {fails}")
        print(f"Status: {status}")

    print("\n=== STARTING DIAGNOSTIC 2 (FIXED INDENTATION) ===")
    import scheduler_diag_2
    scheduler_diag_2.diag_2_exec_count = 0
    scheduler_diag_2.diag_2_swaps = 0
    scheduler_diag_2.diag_2_sections = []
    
    # Run the generator
    stats2 = scheduler_diag_2.generate_schedule(phase='jhs', diagnostic_mode=True, ignore_db_state=True)
    
    print("\n--- RESULTS DIAGNOSTIC 2 ---")
    print(f"Total Execution Count of GLOBAL REBALANCING PASS: {scheduler_diag_2.diag_2_exec_count}")
    print(f"Sections processed by PASS: {scheduler_diag_2.diag_2_sections}")
    print(f"Total Swaps Performed: {scheduler_diag_2.diag_2_swaps}")
    
    if isinstance(stats2, tuple) and len(stats2) >= 3:
        fails2 = stats2[2]
        status2 = stats2[3] if len(stats2) > 3 else "Unknown"
        print(f"Missing subjects / Conflicts count: {fails2}")
        print(f"Status: {status2}")
