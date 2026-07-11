from app import app
from scheduler import generate_schedule; import sys
import builtins; original_print = builtins.print
ctx=app.app_context(); ctx.push()
res, dur, failed, status, diag = generate_schedule(phase='all', commit=False)
print('Failed traces:')
for t in diag.get('trace', []):
  if t.get('section') in ['J34', 'J35', 'J26']:
    print(t)
