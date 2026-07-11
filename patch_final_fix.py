import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

# Revert previous patch_sat_fix.py
code = code.replace("""                                projected = avg_teacher_load_on_day + (cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins)
                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200
                                if projected > max_daily_cap:
                                    teacher_sat_penalty += 50000""",
                                """                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200""")

# Inject the perfect physical capacity check
old_sat = """                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200"""
new_sat = """                                dur = cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins
                                projected_t_load = avg_teacher_load_on_day + dur
                                
                                shift_t_busy = 0
                                if eligible_for_s:
                                    t_id = eligible_for_s[0].id
                                    if t_id in t_busy:
                                        shift_t_busy = len([sl for sl in t_busy[t_id][d] if cfg_temp['start'] <= sl < cfg_temp['end']]) * 5
                                        
                                projected_shift_load = shift_t_busy + dur
                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200
                                
                                if projected_t_load > max_daily_cap or projected_shift_load > shift_capacity:
                                    teacher_sat_penalty += 50000"""

code = code.replace(old_sat, new_sat)

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Applied perfect teacher physical shift capacity constraint.")
