import sys
from scheduler import generate_schedule
from app import app, db
import scheduler

def my_solve(*args, **kwargs):
  return scheduler.solve_day_sequence_original(*args, **kwargs)
scheduler.solve_day_sequence_original = scheduler.solve_day_sequence
# Actually, let's just grep the logs if we print from scheduler.py

