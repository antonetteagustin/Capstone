import os
import sys

with open('scheduler.py', 'r', encoding='utf-8') as f:
    code = f.read()

code_prop = code.replace("""                for d in days:
                    daily_pool = dynamic_days_pools[d]""",
"""                if sec.name == 'J1':
                    print(f"--- DYNAMIC DAYS POOL FOR {sec.name} ---")
                    for dx in days:
                        print(f"{dx}: {len(dynamic_days_pools[dx])}")
                for d in days:
                    daily_pool = dynamic_days_pools[d]""")

with open('scheduler_prop3.py', 'w', encoding='utf-8') as f:
    f.write(code_prop)

from app import app
app.app_context().push()

import scheduler_prop3
try:
    scheduler_prop3.generate_schedule(phase='all', commit=False)
except Exception as e:
    pass
