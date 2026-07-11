import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from scheduler import get_expected_duration
import sqlite3

with app.app_context():
    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("SELECT key, value FROM setting")
    settings = dict(c.fetchall())
    conn.close()

    print("JHS Friday expected duration:")
    dur = get_expected_duration('JHS', 45, 'Friday', settings)
    print(f"spec_dur = {dur}")

