import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

code = code.replace("""                                teacher_sat_penalty = ((avg_teacher_load_on_day / max_daily_cap) ** 4) * 3000""",
                    """                                teacher_sat_penalty = ((avg_teacher_load_on_day / max_daily_cap) ** 4) * 3000
                                if sec.name == 'J34' and s.name == 'Araling Panlipunan' and d == 'Friday':
                                    print(f"Distributor: J34 AP Friday -> avg_load: {avg_teacher_load_on_day}")""")

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Injected debug for avg_load.")
