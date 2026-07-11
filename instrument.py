import sys, re

with open('scheduler.py', 'r', encoding='utf-8') as f:
    code = f.read()

obj1_code = '''
        print(f"[OBJ1] Fifth Pass Item: sec={_sec.id}, sub={_sub.id}, needed={_init_needed}, dyn_placed={_dyn_placed}, req={_sub.meetings_per_week}")
        fifth_pass_placements = []
'''
# Using 8 spaces for indentation
code = code.replace('        fifth_pass_placements = []', obj1_code)

obj2_code = '''
                            print(f"[OBJ23] Placed in Fifth Pass: sec={_sec.id}, sub={_sub.id}, sub_name={_sub.name}, teacher={_t.id}, day={_day}")
                            fifth_pass_placements.append({
'''
code = code.replace('                            fifth_pass_placements.append({', obj2_code)

obj4_code = '''
                print(f"[CRASH AVERTED] INVARIANT VIOLATION: Same-day duplicate for subject_id {sub_id} on {d} in section {s_id}")
                pass
                # raise Exception
'''
code = re.sub(r'raise Exception\(f"INVARIANT VIOLATION: Same-day duplicate.*?\)', obj4_code, code)

with open('scheduler_empirical.py', 'w', encoding='utf-8') as f:
    f.write(code)
