import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

# First, revert the patch_j34_first2.py so we have the pure bug scenario
code = code.replace("""            j34_boost = 0 if sec.name == 'J34' else 1
            return (j34_boost, shift_rank, domain_rank, block_rank, priority_rank, sec.id)""",
            """            return (shift_rank, domain_rank, block_rank, priority_rank, sec.id)""")

# Now, implement the proper teacher saturation hard penalty
old_sat = """                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200"""
new_sat = """                                projected = avg_teacher_load_on_day + (cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins)
                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200
                                if projected > max_daily_cap:
                                    teacher_sat_penalty += 50000"""

code = code.replace(old_sat, new_sat)

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Applied minimal teacher saturation hard penalty fix.")
