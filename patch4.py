import sys
with open('scheduler_patched.py', 'r') as f:
    code = f.read()

patch = """
                if sec.department == 'JHS' and str(sec.grade_level) == '10':
                    print(f'{sec.name} First Pass Failures:', len(local_failed), 'failures')
                    for r in local_failed:
                        print(f'  - {r["day"]}: {r["subject"]}')
"""
code = code.replace('current_failed.extend(local_failed)', patch + '                current_failed.extend(local_failed)')

with open('scheduler_patched4.py', 'w') as f:
    f.write(code)
