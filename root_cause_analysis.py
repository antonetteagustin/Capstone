import sqlite3
import json

def get_settings(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT key, value FROM setting")
    return dict(cursor.fetchall())

def parse_time(t_str):
    if not t_str: return 0
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def get_subjects(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, department, duration_mins, meetings_per_week, grade_level FROM subject")
    return [{"id": r[0], "name": r[1], "department": r[2], "duration_mins": r[3], "meetings_per_week": r[4], "grade_level": r[5]} for r in cursor.fetchall()]

def get_sections(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, grade_level, department FROM section")
    return [{"id": r[0], "name": r[1], "grade_level": r[2], "department": r[3]} for r in cursor.fetchall()]

def get_latest_run_id(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM schedule_run ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    return row[0] if row else None

def get_schedule(conn, run_id):
    cursor = conn.cursor()
    cursor.execute("""
        SELECT section_id, subject_id, day_of_week, start_time, end_time 
        FROM schedule 
        WHERE run_id = ?
    """, (run_id,))
    return [{"section_id": r[0], "subject_id": r[1], "day_of_week": r[2], "start_time": r[3], "end_time": r[4]} for r in cursor.fetchall()]

def main():
    conn = sqlite3.connect('database.db')
    settings = get_settings(conn)
    
    print("--- SETTINGS ---")
    keys = [
        'jhs_am_start', 'jhs_am_end', 'jhs_pm_start', 'jhs_pm_end',
        'jhs_lunch_start', 'jhs_lunch_end', 'jhs_am_break_start', 'jhs_am_break_end',
        'jhs_pm_break_start', 'jhs_pm_break_end'
    ]
    for k in keys:
        print(f"{k}: {settings.get(k, 'N/A')}")
        
    # Calculate available minutes
    jhs_am_start = parse_time(settings.get('jhs_am_start'))
    jhs_am_end = parse_time(settings.get('jhs_am_end'))
    jhs_pm_start = parse_time(settings.get('jhs_pm_start'))
    jhs_pm_end = parse_time(settings.get('jhs_pm_end'))
    
    jhs_lunch_start = parse_time(settings.get('jhs_lunch_start'))
    jhs_lunch_end = parse_time(settings.get('jhs_lunch_end'))
    
    # Breaks
    jhs_am_break_start = parse_time(settings.get('jhs_am_break_start', '0:00'))
    jhs_am_break_end = parse_time(settings.get('jhs_am_break_end', '0:00'))
    jhs_pm_break_start = parse_time(settings.get('jhs_pm_break_start', '0:00'))
    jhs_pm_break_end = parse_time(settings.get('jhs_pm_break_end', '0:00'))
    
    am_mins = max(0, jhs_lunch_start - jhs_am_start)
    pm_mins = max(0, jhs_pm_end - jhs_lunch_end)
    
    am_break_duration = max(0, jhs_am_break_end - jhs_am_break_start)
    pm_break_duration = max(0, jhs_pm_break_end - jhs_pm_break_start)
    
    total_daily = (am_mins - am_break_duration) + (pm_mins - pm_break_duration)
    total_weekly = total_daily * 5
    
    print(f"\n--- CALCULATED JHS MINUTES ---")
    print(f"AM Session: {am_mins} - {am_break_duration} break = {am_mins - am_break_duration}")
    print(f"PM Session: {pm_mins} - {pm_break_duration} break = {pm_mins - pm_break_duration}")
    print(f"Total Daily: {total_daily}")
    print(f"Total Weekly: {total_weekly}")
    
    subjects = get_subjects(conn)
    sections = get_sections(conn)
    
    print("\n--- GRADE 8 & 10 REQUIRED MINUTES ---")
    for grade in ["8", "10"]:
        subs = [s for s in subjects if s['department'] == 'JHS' and (s['grade_level'] == grade or str(grade) in s.get('grade_level', '').split('-') or s.get('grade_level') == '7-10')]
        req_weekly = sum((s['duration_mins'] * (s['meetings_per_week'] or 0)) for s in subs)
        print(f"Grade {grade} Required Weekly Mins: {req_weekly}")
        print(f"Grade {grade} Deficit/Surplus: {total_weekly - req_weekly}")
        print("Subjects:")
        for s in subs:
            print(f"  {s['name']}: {s['duration_mins']} mins x {s['meetings_per_week']} times = {s['duration_mins'] * (s['meetings_per_week'] or 0)}")
            
    run_id = get_latest_run_id(conn)
    if run_id:
        schedule = get_schedule(conn, run_id)
        print(f"\n--- SCHEDULE STATISTICS (Run {run_id}) ---")
        j27 = next((s for s in sections if s['name'] == 'J27'), None)
        if j27:
            j27_sched = [s for s in schedule if s['section_id'] == j27['id']]
            print(f"J27 Total Sessions Scheduled: {len(j27_sched)}")
            
        g8_sections = [s for s in sections if s['grade_level'] == '8']
        for g8 in g8_sections:
            scheds = [s for s in schedule if s['section_id'] == g8['id']]
            print(f"G8 {g8['name']} Total Sessions: {len(scheds)}")

if __name__ == '__main__':
    main()
