from app import app
from scheduler import generate_schedule
import sys, os
sys.stdout = open(os.devnull, 'w')
ctx=app.app_context()
ctx.push()
res, dur, failed, status, diag = generate_schedule(phase='all', commit=False)
sys.stdout = sys.__stdout__
print(diag.keys())
