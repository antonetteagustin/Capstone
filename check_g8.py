import sqlite3
conn = sqlite3.connect('database.db')
print("TLE:")
for r in conn.execute("SELECT name, max_hours_per_day, stay_window_hours FROM teacher WHERE subjects LIKE '%TLE%' AND grade_levels LIKE '%8%'"):
    print(r)
print("AP:")
for r in conn.execute("SELECT name, max_hours_per_day, stay_window_hours FROM teacher WHERE subjects LIKE '%Araling Panlipunan%' AND grade_levels LIKE '%8%'"):
    print(r)
