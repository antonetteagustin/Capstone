import sqlite3
import os
import sys

# Add directory to sys path so we can import app modules
sys.path.append(r'c:\Users\82XM011NPH\Downloads\July 10')

from app import app
from scheduler import generate_schedule

with app.app_context():
    # Run the schedule generator
    print("Running generate_schedule...")
    generate_schedule(phase="JHS", commit=True)
    print("Done!")
