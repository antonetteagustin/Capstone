import sys
import os
sys.path.insert(0, os.path.abspath('.'))
import traceback
from app import app, db
from scheduler import generate_schedule

with app.app_context():
    try:
        generate_schedule(phase='all', commit=False, mode='PRECHECK')
    except Exception as e:
        traceback.print_exc()
