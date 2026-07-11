import os
import time
from flask import Flask
from models import db, Schedule, ScheduleRun
from scheduler import generate_schedule

app = Flask(__name__)
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'database.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db.init_app(app)

with app.app_context():
    print("Generating SHS schedule only...")
    # This will use the existing JHS schedules from the DB and load them via our fixed locked_jhs logic
    start_time = time.time()
    generate_schedule(phase='shs', commit=True)
    print(f"Schedule generation complete in {time.time() - start_time:.2f}s.")
