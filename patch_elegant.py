import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

# Restore original distributor then apply elegant patch
code = code.replace("""                                dur = cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins
                                projected_t_load = avg_teacher_load_on_day + dur
                                
                                shift_t_busy = 0
                                if eligible_for_s:
                                    t_id = eligible_for_s[0].id
                                    if t_id in t_busy:
                                        shift_t_busy = len([sl for sl in t_busy[t_id][d] if cfg_temp['start'] <= sl < cfg_temp['end']]) * 5
                                        
                                projected_shift_load = shift_t_busy + dur
                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200
                                
                                if projected_t_load > max_daily_cap or projected_shift_load > shift_capacity:
                                    teacher_sat_penalty += 50000""",
                                """                                teacher_sat_penalty = ((avg_teacher_load_on_day / max_daily_cap) ** 4) * 3000""")

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Applied exponential teacher saturation penalty.")
