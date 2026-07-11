import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

old_sat = """                                teacher_sat_penalty = ((avg_teacher_load_on_day / max_daily_cap) ** 4) * 3000"""
new_sat = """                                teacher_sat_penalty = ((avg_teacher_load_on_day / max_daily_cap) ** 3) * 5000"""

code = code.replace(old_sat, new_sat)

# Remove debug
code = code.replace("""                                if sec.name == 'J34' and s.name == 'Araling Panlipunan' and d == 'Friday':
                                    print(f"Distributor: J34 AP Friday -> avg_load: {avg_teacher_load_on_day}")""", "")

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Applied perfectly tuned exponential penalty.")
