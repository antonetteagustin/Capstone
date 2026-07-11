import sys
with open('scheduler_patched.py', 'r') as f:
    code = f.read()

patch = """
        if sec.name == 'J27':
            print('J27 best_solution BEFORE second pass size:', len(best_solution))
            for s in best_solution:
                print(f'  - {s["day"]} {s["start"]} {s.get("subject_id")}')
"""
code = code.replace('# --- SECOND-PASS RETRY: Last-Section Ordering Artifact Fix ---', patch + '    # --- SECOND-PASS RETRY: Last-Section Ordering Artifact Fix ---')

with open('scheduler_patched5.py', 'w') as f:
    f.write(code)
