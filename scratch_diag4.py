import sqlite3

def run():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    run_id = 3
    
    # Check what classes Teacher 13 is teaching
    c.execute("""
        SELECT s.name, sch.day_of_week, sch.start_time, sch.end_time 
        FROM schedule sch
        JOIN section s ON sch.section_id = s.id
        WHERE sch.run_id=? AND sch.teacher_id=13
        ORDER BY sch.start_time
    """, (run_id,))
    t13_sched = c.fetchall()
    print("\nTeacher 13 Schedule:")
    for row in t13_sched:
        print(f"  {row[0]} | {row[1]} | {row[2]}-{row[3]}")

if __name__ == '__main__':
    run()
