import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

code = code.replace("if get_section_day_config(sec, nd)['is_active'] and nd != d:", "if nd != d:")

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Fixed is_active")
