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
    
    cursor = conn.cursor()
    cursor.execute("SELECT name, duration_mins, meetings_per_week, grade_level FROM subject WHERE department='JHS'")
    subjects = cursor.fetchall()
    
    g8_req = 0
    g10_req = 0
    out.append("### 2. Section Requirements & Deficits")
    for name, dur, mpw, gl in subjects:
        if gl == '8' or gl == '7-10' or '8' in str(gl).split('-'):
            g8_req += dur * mpw
        if gl == '10' or gl == '7-10' or '10' in str(gl).split('-'):
            g10_req += dur * mpw
            
    out.append(f"- **Grade 8 Required Weekly**: {g8_req} mins")
    out.append(f"  - Math: {total_weekly} (available) - {g8_req} (req) = {total_weekly - g8_req} mins leeway.")
    out.append(f"- **Grade 10 Required Weekly**: {g10_req} mins")
    out.append(f"  - Math: {total_weekly} (available) - {g10_req} (req) = {total_weekly - g10_req} mins leeway.")
    
    if g8_req > total_weekly or g10_req > total_weekly:
        out.append("**⚠️ FATAL DEFICIT:** The required instructional minutes exceed the available shift time. Mathematically impossible to schedule.")
        
    out.append("\n### 3. J27 (Grade 10) Scheduling Analysis")
    cursor.execute("SELECT id, conflict_log FROM schedule_run ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    if row and row[1]:
        log_data = json.loads(row[1]) if row[1].startswith('{') else None
        if log_data and 'trace' in log_data:
            j27_traces = [t for t in log_data['trace'] if t.get('section') == 'J27']
            out.append(f"- Number of failing subjects for J27: {len(j27_traces)}")
            for t in j27_traces:
                out.append(f"  - {t['subject']}: req {t['required']}, actual {t['actual']}, deficit {t['deficit']}. Reason: {t['reason_code']}")
                
        if log_data and 'curriculum_audit' in log_data:
            out.append("\n### 4. G8 Sections Analysis")
            missing_g8 = ['J16', 'J17', 'J18', 'J19']
            for sname in missing_g8:
                traces = [t for t in log_data['curriculum_audit'] if t.get('section') == sname]
                out.append(f"- **{sname}** failing subjects:")
                for t in traces:
                    out.append(f"  - {t['subject']}: req {t['required']}, actual {t['actual']}, deficit {t['deficit']}. Reason: {t.get('reason_raw', t.get('reason_code', 'Unknown'))}")
    
    with open('root_cause_report2.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))

if __name__ == '__main__':
    check_deficits()
