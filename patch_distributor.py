import sys
import re

with open('scheduler.py', 'r') as f:
    code = f.read()

old_sat_logic = """                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200"""
new_sat_logic = """                                projected_t_load = avg_teacher_load_on_day + (cfg_temp['spec_dur'] if cfg_temp['is_special'] else s.duration_mins)
                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200
                                if projected_t_load > shift_capacity:
                                    teacher_sat_penalty += 50000"""

code = code.replace(old_sat_logic, new_sat_logic)

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Patched distributor to prevent physical teacher saturation beyond shift capacity.")
