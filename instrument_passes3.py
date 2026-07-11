import re

with open('scheduler.py', 'r', encoding='utf-8') as f:
    code = f.read()

# Add pass names
code = code.replace("slot_entry = {", "slot_entry = {'pass_name': 'Primary Solver', ")
code = code.replace("current_sch.append({'section_id': sec.id,", "current_sch.append({'pass_name': 'Pass 2', 'section_id': sec.id,")
code = code.replace("third_pass_candidates.append({", "third_pass_candidates.append({'pass_name': 'Pass 3', ")
code = code.replace("fifth_pass_placements.append({", "fifth_pass_placements.append({'pass_name': 'Fifth Pass', ")

# Instrument Fifth Pass to log the pool size and teacher ID when locked
target_elig = """            if _locked_t_id:
                _elig = [_t for _t in teachers if _t.id == _locked_t_id]"""
                
replacement_elig = """            if _locked_t_id:
                _elig = [_t for _t in teachers if _t.id == _locked_t_id]
                print(f"[VERIFY FIFTH PASS] sec={_sec.id}, sub={_sub.id} -> Teacher locked to {_locked_t_id}. Pool size: {len(_elig)}")
"""
code = code.replace(target_elig, replacement_elig)

target_else = """            else:
                # Apply adviser rule (same as main scheduler)
                _elig = apply_adviser_rule("""
                
replacement_else = """            else:
                # Apply adviser rule (same as main scheduler)
                _elig = apply_adviser_rule(
"""
code = code.replace(target_else, replacement_else)

# Suppress invariant exceptions
code = re.sub(r'raise Exception\(f"INVARIANT VIOLATION: Same-day duplicate.*?\)', 'pass', code)
code = re.sub(r'raise Exception\(f"INVARIANT VIOLATION: Over-delivered.*?\)', 'pass', code)

with open('scheduler_empirical3.py', 'w', encoding='utf-8') as f:
    f.write(code)
