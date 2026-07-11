import sqlite3
import os

basedir = os.path.abspath(os.path.dirname('c:/Users/82XM011NPH/Downloads/July 11/app.py'))
db_path = os.path.join(basedir, 'database.db')

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

print("--- Active ScheduleRuns ---")
cursor.execute("SELECT id, is_active, department FROM schedule_run WHERE is_active = 1")
runs = cursor.fetchall()
for r in runs:
    print(f"Run ID: {r[0]}, Active: {r[1]}, Department: {r[2]}")

print("\n--- .first() logic ---")
cursor.execute("SELECT id, department FROM schedule_run WHERE is_active = 1 ORDER BY id ASC LIMIT 1")
first_run = cursor.fetchone()
if first_run:
    print(f".first() picks Run ID: {first_run[0]} (Department: {first_run[1]})")

print("\n--- SHS Schedules ---")
cursor.execute("SELECT count(*), run_id FROM schedule WHERE section_id IN (SELECT id FROM section WHERE department = 'SHS') GROUP BY run_id")
shs_schedules = cursor.fetchall()
for s in shs_schedules:
    print(f"Found {s[0]} SHS schedules under Run ID: {s[1]}")

conn.close()
