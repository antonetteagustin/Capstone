from app import app, db
from scheduler import generate_schedule
import scheduler
import sys
ctx=app.app_context(); ctx.push()
old_solve = scheduler.solve_day_sequence
old_generate = generate_schedule
def generate_schedule_debug(*args, **kwargs):
  return old_generate(*args, **kwargs)
# We just want to inspect the final Schedule.query

