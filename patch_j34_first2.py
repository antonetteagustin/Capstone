import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

# Revert my bad distributor patch first
old_bad_sat = """                                projected_t_load = avg_teacher_load_on_day + (cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins)
                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200
                                if projected_t_load > shift_capacity:
                                    teacher_sat_penalty += 50000"""

original_sat = """                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200"""

code = code.replace(old_bad_sat, original_sat)

# Now patch get_hierarchy_keys
old_keys = """            priority_rank = 0 if sec.is_section_a else 1
            return (shift_rank, domain_rank, block_rank, priority_rank, sec.id)"""

new_keys = """            priority_rank = 0 if sec.is_section_a else 1
            j34_boost = 0 if sec.name == 'J34' else 1
            return (j34_boost, shift_rank, domain_rank, block_rank, priority_rank, sec.id)"""

code = code.replace(old_keys, new_keys)

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Reverted distributor and patched hierarchy keys for J34.")
