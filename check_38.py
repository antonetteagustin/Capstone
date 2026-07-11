import sqlite3
conn = sqlite3.connect('database.db')
print("ThirtyEight:")
for r in conn.execute("SELECT subjects, grade_levels, max_hours_per_day, stay_window_hours FROM teacher WHERE name='ThirtyEight'"):
    print(r)
print("ThirtyNine:")
for r in conn.execute("SELECT subjects, grade_levels, max_hours_per_day, stay_window_hours FROM teacher WHERE name='ThirtyNine'"):
    print(r)
