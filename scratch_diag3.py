import sqlite3

def run():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    run_id = 3
    
    # Let's check Teacher 12, 13, 37, 38, 4, 8, 19, 23, 24, 60, 64, 54, 55 (Teachers for J34 and J35)
    teacher_ids = [12, 13, 37, 38, 4, 8, 19, 23, 24, 60, 64, 54, 55]
    
    print(f"{'ID':<4} | {'Name':<15} | {'MaxH':<4} | {'Stay':<4} | {'Earliest':<8} | {'Latest':<8} | {'Total Mins':<10} | {'Count'}")
    print("-" * 80)
    
    for tid in teacher_ids:
        c.execute("SELECT name, max_hours_per_day, stay_window_hours FROM teacher WHERE id=?", (tid,))
        trow = c.fetchone()
        if not trow: continue
        name, max_h, stay_h = trow
        
        c.execute("SELECT day_of_week, start_time, end_time FROM schedule WHERE run_id=? AND teacher_id=?", (run_id, tid))
        scheds = c.fetchall()
        
        if not scheds:
            print(f"{tid:<4} | {name:<15} | {max_h:<4} | {stay_h:<4} | {'N/A':<8} | {'N/A':<8} | {'0':<10} | 0")
            continue
            
        earliest = min(s[1] for s in scheds)
        latest = max(s[2] for s in scheds)
        
        # Calculate total minutes taught per week just to see undertime status
        total_mins = 0
        for day, start, end in scheds:
            sh, sm = map(int, start.split(':'))
            eh, em = map(int, end.split(':'))
            total_mins += (eh * 60 + em) - (sh * 60 + sm)
            
        print(f"{tid:<4} | {name:<15} | {max_h:<4} | {stay_h:<4} | {earliest:<8} | {latest:<8} | {total_mins:<10} | {len(scheds)}")

    print("\nLet's also look at J35's exact missing subjects and which teachers were available but couldn't be scheduled.")
    # Check what classes Teacher 12 and 13 are teaching
    c.execute("""
        SELECT s.name, sch.day_of_week, sch.start_time, sch.end_time 
        FROM schedule sch
        JOIN section s ON sch.section_id = s.id
        WHERE sch.run_id=? AND sch.teacher_id=12
        ORDER BY sch.start_time
    """, (run_id,))
    t12_sched = c.fetchall()
    print("\nTeacher 12 Schedule:")
    for row in t12_sched:
        print(f"  {row[0]} | {row[1]} | {row[2]}-{row[3]}")

if __name__ == '__main__':
    run()
