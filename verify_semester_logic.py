import json
from app import app
from models import Subject, db
import os

with app.app_context():
    # Load curriculum config
    try:
        with open('curriculum_config.json', 'r') as f:
            curriculum_config = json.load(f)
        sem1_ids = set(curriculum_config.get("SHS", {}).get("SEM1", []))
        sem2_ids = set(curriculum_config.get("SHS", {}).get("SEM2", []))
    except Exception as e:
        sem1_ids = set()
        sem2_ids = set()
        print(f"Error loading curriculum config: {e}")

    shs_subjects = Subject.query.filter_by(department='SHS').all()
    
    unmapped = []
    mapped_sem1 = []
    mapped_sem2 = []
    
    print("=== SHS Subject Mapping Report ===")
    
    for sub in shs_subjects:
        if sub.id in sem1_ids:
            mapped_sem1.append(sub)
        elif sub.id in sem2_ids:
            mapped_sem2.append(sub)
        else:
            if getattr(sub, 'meetings_per_week', 1) == 0:
                print(f"[BYPASS-SPECIAL] {sub.name} (ID: {sub.id}) - Special Subject (0 meetings/week)")
            else:
                unmapped.append(sub)
                
    print(f"\n[MAPPED TO SEM1] ({len(mapped_sem1)} subjects):")
    for s in mapped_sem1:
        print(f"  - {s.name} (ID: {s.id})")
        
    print(f"\n[MAPPED TO SEM2] ({len(mapped_sem2)} subjects):")
    for s in mapped_sem2:
        print(f"  - {s.name} (ID: {s.id})")
        
    print(f"\n[UNMAPPED / ANNUAL FALLBACK] ({len(unmapped)} subjects):")
    for s in unmapped:
        print(f"  - {s.name} (ID: {s.id})")
        
    print("\n=== Validation Simulation ===")
    
    def simulate_check(sub, active_sem):
        if getattr(sub, 'meetings_per_week', 1) == 0:
            return True, "BYPASSED (Special)"
        if sub.id in sem1_ids or sub.id in sem2_ids:
            if active_sem == "SEM1" and sub.id in sem1_ids:
                return True, "ACCEPTED (Mapped SEM1)"
            if active_sem == "SEM2" and sub.id in sem2_ids:
                return True, "ACCEPTED (Mapped SEM2)"
            return False, "REJECTED (Wrong Semester)"
        return True, "ACCEPTED (Fallback/Annual)"

    print("Testing SEM1 run against mapped SEM2 subjects...")
    all_correct = True
    for s in mapped_sem2:
        res, msg = simulate_check(s, "SEM1")
        if res is not False:
            all_correct = False
            print(f"  ERROR: {s.name} should be rejected in SEM1 but got {msg}")
    if all_correct:
        print("  -> SUCCESS: All SEM2 subjects properly rejected in SEM1.")

    print("Testing SEM2 run against mapped SEM1 subjects...")
    all_correct = True
    for s in mapped_sem1:
        res, msg = simulate_check(s, "SEM2")
        if res is not False:
            all_correct = False
            print(f"  ERROR: {s.name} should be rejected in SEM2 but got {msg}")
    if all_correct:
        print("  -> SUCCESS: All SEM1 subjects properly rejected in SEM2.")
