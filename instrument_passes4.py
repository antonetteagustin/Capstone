import re

def instrument():
    with open('scheduler.py', 'r', encoding='utf-8') as f:
        code = f.read()
        
    # Instrument Pass Names
    code = code.replace("slot_entry = {", "slot_entry = {'pass_name': 'Primary Solver', ")
    code = code.replace("current_sch.append({'section_id': sec.id,", "current_sch.append({'pass_name': 'Pass 2', 'section_id': sec.id,")
    code = code.replace("third_pass_candidates.append({", "third_pass_candidates.append({'pass_name': 'Pass 3', ")
    
    # Pass 4 doesn't append new dicts, it just re-runs the primary solver solver which uses Primary Solver pass_name. That's fine.
    
    # Fifth Pass
    code = code.replace("fifth_pass_placements.append({", "fifth_pass_placements.append({'pass_name': 'Fifth Pass', ")

    # We also need to catch the Multiple Teachers invariant and print the detailed report
    target_invariant = """            if len(final_teacher_counts[s_id][sub_id]) > 1:
                raise Exception(f"INVARIANT VIOLATION: Multiple teachers {final_teacher_counts[s_id][sub_id]} assigned to subject_id {sub_id} in section {s_id}")"""
                
    replacement_invariant = """            if len(final_teacher_counts[s_id][sub_id]) > 1:
                print("\\n[MIXING DETECTED]")
                print(f"section_id: {s_id}")
                print(f"subject_id: {sub_id}")
                print(f"teacher_ids: {final_teacher_counts[s_id][sub_id]}\\n")
                
                violating_placements = [pl for pl in (best_solution or []) if pl.get('section_id') == s_id and pl.get('subject_id') == sub_id and pl.get('teacher_id') is not None]
                for pl in violating_placements:
                    print(f"Teacher {pl['teacher_id']}:")
                    print(f"    pass_name: {pl.get('pass_name', 'Unknown')}")
                    print(f"    day: {pl['day']}")
                    print(f"    start: {pl.get('start', pl.get('start_time'))}")
                
                print("\\nFull placement history for this section/subject:")
                for pl in violating_placements:
                    print(f"  {pl}")
                    
                raise Exception(f"INVARIANT VIOLATION: Multiple teachers {final_teacher_counts[s_id][sub_id]} assigned to subject_id {sub_id} in section {s_id}")"""
    
    code = code.replace(target_invariant, replacement_invariant)
    
    # Also ignore Same-day duplicate for now to allow multiple teacher exception to be caught if it happens after
    # But wait, same-day duplicate check is after multiple-teachers check! So we don't need to suppress it.
    
    with open('scheduler_empirical4.py', 'w', encoding='utf-8') as f:
        f.write(code)

if __name__ == '__main__':
    instrument()
