import sqlite3

def run():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    run_id = 3
    
    # Check what classes Teacher 37 is teaching
    c.execute("""
        SELECT s.name, sch.day_of_week, sch.start_time, sch.end_time 
        FROM schedule sch
        JOIN section s ON sch.section_id = s.id
        WHERE sch.run_id=? AND sch.teacher_id=37
        ORDER BY sch.day_of_week, sch.start_time
    """, (run_id,))
    t37_sched = c.fetchall()
    print("\nTeacher 37 Schedule:")
    days = {}
    for row in t37_sched:
        sec, day, start, end = row
        if day not in days: days[day] = []
        days[day].append(f"{sec} ({start}-{end})")
    for day, lst in days.items():
        print(f"  {day}: {lst}")

if __name__ == '__main__':
    run()
