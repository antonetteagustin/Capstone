import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

# Modify section ordering logic in generate_schedule
# Locate: target_sections.sort(key=lambda s: (s.department != 'SHS', s.grade_level, s.name))
old_sort = "target_sections.sort(key=lambda s: (s.department != 'SHS', s.grade_level, s.name))"
new_sort = "target_sections.sort(key=lambda s: (0 if s.name == 'J34' else 1, s.department != 'SHS', s.grade_level, s.name))"

code = code.replace(old_sort, new_sort)

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Patched section ordering to prioritize J34.")
