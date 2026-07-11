import sqlite3

def run():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    
    sections_to_check = ['J19', 'J26', 'J33', 'J34', 'J35']
    run_id = 3
    
    # 1. Get Section IDs
    section_ids = {}
    for sec in sections_to_check:
        c.execute("SELECT id FROM section WHERE name=?", (sec,))
        row = c.fetchone()
        if row:
            section_ids[sec] = row[0]
            
    # 2. Get missing subjects from ScheduleRun conflict_log for run 3
    import json
    c.execute("SELECT conflict_log FROM schedule_run WHERE id=?", (run_id,))
    row = c.fetchone()
    if not row:
        print("Run 3 not found.")
        return
        
    log = json.loads(row[0])
    audit = log.get('curriculum_audit', [])
    
    missing = {}
    for entry in audit:
        sec = entry['section']
        if sec in sections_to_check:
            if sec not in missing:
                missing[sec] = []
            missing[sec].append(entry)
            
    print("=== MISSING SUBJECTS ===")
    for sec, misses in missing.items():
        print(f"Section {sec}:")
        for m in misses:
            print(f"  {m['subject']} (Req: {m['required']}, Act: {m['actual']})")
            
    # 3. Check Section Occupied Slots
    print("\n=== SECTION OCCUPIED SLOTS ===")
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    for sec in sections_to_check:
        sec_id = section_ids.get(sec)
        if not sec_id:
            continue
        c.execute("SELECT day_of_week, start_time, end_time, subject_id FROM schedule WHERE run_id=? AND section_id=?", (run_id, sec_id))
        scheds = c.fetchall()
        
        day_scheds = {d: [] for d in days}
        for day, start, end, sub_id in scheds:
            day_scheds[day].append((start, end))
            
        print(f"Section {sec}:")
        for day in days:
            slots = day_scheds[day]
            slots.sort()
            print(f"  {day}: {slots}")
            
    # 4. Check Teacher Availability for Missing Subjects
    # Wait, how do we know WHICH teacher is assigned to teach a subject to a section?
    # Usually it's in the Subject or Teacher model. Let's see if there's a predefined assignment.
    # Actually, in some systems, any teacher with the right subject and grade level can be picked.
    # Let's check Teacher subjects.
    
    print("\n=== POTENTIAL TEACHERS FOR MISSING ===")
    c.execute("SELECT id, name, subjects, department, grade_levels, max_hours_per_day, stay_window_hours FROM teacher WHERE is_active=1")
    teachers = c.fetchall()
    
    for sec, misses in missing.items():
        # Get section grade level
        c.execute("SELECT grade_level FROM section WHERE name=?", (sec,))
        grade_level = c.fetchone()[0]
        
        for m in misses:
            subj = m['subject']
            # Find teachers who can teach this subject and grade
            capable = []
            for tid, tname, tsubj, tdept, tgrades, max_h, stay_h in teachers:
                if tsubj and subj in tsubj:
                    if tgrades and str(grade_level) in tgrades.split(','):
                        capable.append((tid, tname))
            print(f"{sec} - {subj}: Capable Teachers = {len(capable)} {capable}")
            
            # Check schedules for these capable teachers
            for tid, tname in capable:
                c.execute("SELECT day_of_week, start_time, end_time FROM schedule WHERE run_id=? AND teacher_id=?", (run_id, tid))
                tscheds = c.fetchall()
                print(f"  Teacher {tname} has {len(tscheds)} assignments.")

if __name__ == '__main__':
    run()
