import sqlite3
import json

def get_settings(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT key, value FROM setting")
    return dict(cursor.fetchall())

def parse_time(t_str):
    if not t_str or t_str == 'N/A': return 0
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def format_time(mins):
    return f"{mins // 60:02d}:{mins % 60:02d}"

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
    cursor.execute("SELECT id, conflict_log FROM schedule_run ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    return row

def get_schedule(conn, run_id):
    cursor = conn.cursor()
    cursor.execute("""
        SELECT section_id, subject_id, day_of_week, start_time, end_time, teacher_id 
        FROM schedule 
        WHERE run_id = ?
    """, (run_id,))
    return [{"section_id": r[0], "subject_id": r[1], "day_of_week": r[2], "start_time": r[3], "end_time": r[4], "teacher_id": r[5]} for r in cursor.fetchall()]

def get_teachers(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT id, name FROM teacher")
    return {r[0]: r[1] for r in cursor.fetchall()}

def check_deficits():
    conn = sqlite3.connect('database.db')
    settings = get_settings(conn)
    
    jhs_am_start = parse_time(settings.get('jhs_am_start', '07:00'))
    jhs_am_end = parse_time(settings.get('jhs_am_end', '11:00'))
    jhs_pm_start = parse_time(settings.get('jhs_pm_start', '12:00'))
    jhs_pm_end = parse_time(settings.get('jhs_pm_end', '16:00'))
    
    jhs_am_break_start = parse_time(settings.get('jhs_am_break_start', '08:30'))
    jhs_am_break_end = parse_time(settings.get('jhs_am_break_end', '08:45'))
    jhs_pm_break_start = parse_time(settings.get('jhs_pm_break_start', '13:30'))
    jhs_pm_break_end = parse_time(settings.get('jhs_pm_break_end', '13:45'))
    
    am_duration = (jhs_am_end - jhs_am_start) - (jhs_am_break_end - jhs_am_break_start)
    pm_duration = (jhs_pm_end - jhs_pm_start) - (jhs_pm_break_end - jhs_pm_break_start)
    
    total_daily = am_duration + pm_duration
    total_weekly = total_daily * 5
    
    out = []
    out.append("### 1. Available Instructional Minutes")
    out.append(f"- **AM Shift**: {settings.get('jhs_am_start')} to {settings.get('jhs_am_end')} (Break: {settings.get('jhs_am_break_start')}-{settings.get('jhs_am_break_end')}) -> **{am_duration} mins**")
    out.append(f"- **PM Shift**: {settings.get('jhs_pm_start')} to {settings.get('jhs_pm_end')} (Break: {settings.get('jhs_pm_break_start')}-{settings.get('jhs_pm_break_end')}) -> **{pm_duration} mins**")
    out.append(f"- **Total Daily Available**: **{total_daily} mins**")
    out.append(f"- **Total Weekly Available**: **{total_weekly} mins**\n")
    
    out.append("### 2. Section Requirements & Deficits")
    subjects = get_subjects(conn)
    
    g8_subs = [s for s in subjects if s['department'] == 'JHS' and ('8' == str(s['grade_level']) or '7-10' in str(s['grade_level']))]
    g10_subs = [s for s in subjects if s['department'] == 'JHS' and ('10' == str(s['grade_level']) or '7-10' in str(s['grade_level']))]
    
    def calc_req(subs):
        return sum((s['duration_mins'] * (s['meetings_per_week'] or 0)) for s in subs)
        
    req8 = calc_req(g8_subs)
    req10 = calc_req(g10_subs)
    
    out.append(f"- **Grade 8 Required Weekly**: {req8} mins")
    if req8 > total_weekly:
        out.append(f"  - ⚠️ **DEFICIT DETECTED**: Missing {req8 - total_weekly} mins/week")
    else:
        out.append(f"  - ✅ Surplus: {total_weekly - req8} mins/week")
        
    out.append(f"- **Grade 10 Required Weekly**: {req10} mins")
    if req10 > total_weekly:
        out.append(f"  - ⚠️ **DEFICIT DETECTED**: Missing {req10 - total_weekly} mins/week")
    else:
        out.append(f"  - ✅ Surplus: {total_weekly - req10} mins/week")
        
    run_row = get_latest_run_id(conn)
    if run_row:
        run_id, conflict_log = run_row
        schedule = get_schedule(conn, run_id)
        sections = get_sections(conn)
        teachers = get_teachers(conn)
        
        j27 = next((s for s in sections if s['name'] == 'J27'), None)
        out.append("\n### 3. J27 (Grade 10) Scheduling Analysis")
        
        # Look for J27 in conflict_log or schedule
        if j27:
            j27_sched = [s for s in schedule if s['section_id'] == j27['id']]
            out.append(f"- Total J27 Scheduled Sessions: {len(j27_sched)}")
            
            # Group by subject
            j27_subj = {}
            for s in j27_sched:
                j27_subj[s['subject_id']] = j27_subj.get(s['subject_id'], 0) + 1
            
            out.append("- Scheduled Subject Counts for J27:")
            for sub in g10_subs:
                count = j27_subj.get(sub['id'], 0)
                out.append(f"  - {sub['name']}: {count}/{sub['meetings_per_week']}")
                
        out.append("\n### 4. G8 Sections Analysis")
        missing_g8 = ['J16', 'J17', 'J18', 'J19']
        for sname in missing_g8:
            sec = next((s for s in sections if s['name'] == sname), None)
            if sec:
                sched = [s for s in schedule if s['section_id'] == sec['id']]
                sec_subj = {}
                for s in sched:
                    sec_subj[s['subject_id']] = sec_subj.get(s['subject_id'], 0) + 1
                
                out.append(f"- **{sname}** scheduled counts:")
                for sub in g8_subs:
                    if sub['name'] in ['AP', 'TLE']:
                        count = sec_subj.get(sub['id'], 0)
                        out.append(f"  - {sub['name']}: {count}/{sub['meetings_per_week']}")
                        
        if conflict_log:
            out.append("\n### 5. Relevant Conflict Logs")
            # extract parts of log mentioning J27 or G8 missing sessions
            import re
            lines = conflict_log.split('\n')
            j27_logs = [l for l in lines if 'J27' in l][:10]
            if j27_logs:
                out.append("- J27 Logs:")
                for l in j27_logs:
                    out.append(f"  > {l}")
            
            # general scheduling order? The conflict log usually has 'Failed to schedule...'
            g8_logs = [l for l in lines if any(x in l for x in ['J16', 'J17', 'J18', 'J19']) and 'Failed to schedule' in l][:10]
            if g8_logs:
                out.append("- G8 Logs:")
                for l in g8_logs:
                    out.append(f"  > {l}")
    
    with open('root_cause_report.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))

if __name__ == '__main__':
    check_deficits()
