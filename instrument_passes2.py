import re
with open('scheduler.py', 'r', encoding='utf-8') as f:
    code = f.read()

# Primary
code = code.replace("slot_entry = {", "slot_entry = {'pass_name': 'Primary Solver', ")

# Pass 2
code = code.replace("current_sch.append({'section_id': sec.id,", "current_sch.append({'pass_name': 'Pass 2', 'section_id': sec.id,")

# Pass 3
code = code.replace("third_pass_candidates.append({", "third_pass_candidates.append({'pass_name': 'Pass 3', ")

# Pass 5
code = code.replace("fifth_pass_placements.append({", "fifth_pass_placements.append({'pass_name': 'Fifth Pass', ")

# Remove invariant exceptions so it runs
code = re.sub(r'raise Exception\(f"INVARIANT VIOLATION: Same-day duplicate.*?\)', 'pass', code)
code = re.sub(r'raise Exception\(f"INVARIANT VIOLATION: Over-delivered.*?\)', 'pass', code)

with open('scheduler_empirical2.py', 'w', encoding='utf-8') as f:
    f.write(code)
