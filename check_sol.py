from app import app
from scheduler import generate_schedule
import sys, os
sys.stdout = open(os.devnull, 'w')
ctx=app.app_context()
ctx.push()
res, dur, failed, status, diag = generate_schedule(phase='all', commit=False)
sys.stdout = sys.__stdout__
for s in diag.get('best_solution', []):
  if s.get('section_id') in [34, 35, 26] and s.get('day') == 'Friday':
    print('SCHEDULE:', s['section_id'], s['day'], s.get('subject_name', s.get('subject_id')), s['start'])
