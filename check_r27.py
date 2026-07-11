import sqlite3
conn = sqlite3.connect('database.db')
print(conn.execute("SELECT section_id, start_time, end_time, day_of_week, subject_id, teacher_id FROM schedule WHERE room_id=27 AND day_of_week='Friday'").fetchall())
