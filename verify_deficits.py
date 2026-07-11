"""
Verification script for unresolved schedule deficits.
Runs generation, extracts the final placed schedule, rebuilds resource maps,
and performs an independent intersection analysis to prove whether unresolvable
sessions are "Truly impossible" or "Algorithmically abandoned".
"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, Teacher, Classroom, Section, Subject
from scheduler import generate_schedule, time_to_min, min_to_time, get_section_day_config, apply_adviser_rule

def get_teachers_by_sub_gl():
    teachers = Teacher.query.filter_by(is_active=True).all()
    subjects = Subject.query.all()
    teachers_by_sub_gl = {}
    for sub in subjects:
        teachers_by_sub_gl[sub.id] = {}
        for gl in range(7, 13):
            teachers_by_sub_gl[sub.id][str(gl)] = []
    
    for t in teachers:
        if not t.is_active or not t.subjects: continue
        t_subs = [s.strip() for s in t.subjects.split(',')]
        t_gls = [g.strip().replace('GRADE', '').strip() for g in (t.grade_levels or '').upper().split(',')]
        for sub in subjects:
            if sub.name.strip() in t_subs:
                for gl in t_gls:
                    if gl in teachers_by_sub_gl[sub.id]:
                        teachers_by_sub_gl[sub.id][gl].append(t)
    return teachers_by_sub_gl

def run_verification():
    with app.app_context():
        print("Running JHS schedule generation...")
        success, duration, conflicts, reason, diag = generate_schedule(
            phase='jhs', commit=False, mode='GENERATION', 
            ignore_db_state=True, stop_check=lambda: False
        )
        
        audit = diag.get('curriculum_audit', [])
        unresolvable_records = [r for r in audit if r.get('deficit', 0) > 0]
        
        if not unresolvable_records:
            print("No deficits found in this run!")
            return
            
        best_solution = diag.get('best_solution', [])
        print(f"\nFound {len(unresolvable_records)} unresolvable (section, subject) pairs. Rebuilding maps from {len(best_solution)} placements...\n")
        
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
        teachers = Teacher.query.filter_by(is_active=True).all()
        classrooms = Classroom.query.all()
        sections = Section.query.filter_by(department='JHS').all()
        
        fp_t_busy = {t.id: {d: set() for d in days} for t in teachers}
        fp_r_busy = {r.id: {d: set() for d in days} for r in classrooms}
        fp_sec_busy = {s.id: {d: set() for d in days} for s in sections}
        
        for p in best_solution:
            s_min = time_to_min(p['start'])
            e_min = time_to_min(p['end'])
            slots = set(range(s_min, e_min, 5))
            if p.get('teacher_id') and p['teacher_id'] in fp_t_busy:
                fp_t_busy[p['teacher_id']][p['day']].update(slots)
            if p.get('room_id') and p['room_id'] in fp_r_busy:
                fp_r_busy[p['room_id']][p['day']].update(slots)
            if p.get('section_id') and p['section_id'] in fp_sec_busy:
                fp_sec_busy[p['section_id']][p['day']].update(slots)
                
        teachers_by_sub_gl = get_teachers_by_sub_gl()
        
        truly_impossible = 0
        algorithmically_abandoned = 0
        
        for r in unresolvable_records:
            sec_id = r['section_id']
            sub_id = r['subject_id']
            sec = next((s for s in sections if s.id == sec_id), None)
            sub = Subject.query.get(sub_id)
            if not sec or not sub:
                continue
                
            needed = r['deficit']
            print(f"--- Deficit: {sec.name} -> {sub.name} (Missing {needed}) ---")
            
            elig_raw = teachers_by_sub_gl.get(sub.id, {}).get(str(sec.grade_level), [])
            elig = apply_adviser_rule(elig_raw, sec)
            
            is_lab = getattr(sub, 'requires_lab', False)
            lab_room_id = getattr(sub, 'lab_room_id', None)
            if is_lab:
                if lab_room_id:
                    c_rooms = [rm for rm in classrooms if rm.id == lab_room_id]
                else:
                    c_rooms = [rm for rm in classrooms if rm.room_type == 'Laboratory' and rm.building in [sec.department, 'Both']]
            else:
                c_rooms = [rm for rm in classrooms if rm.id == sec.room_id] if sec.room_id else []
                
            print(f"  Eligible Teachers : {len(elig)}")
            print(f"  Eligible Rooms    : {len(c_rooms)}")
            
            # Check if any valid slot exists
            valid_placements_found = []
            
            for d in days:
                cfg = get_section_day_config(sec, d)
                dur_eff = cfg['spec_dur'] if cfg['is_special'] and cfg['spec_dur'] else sub.duration_mins
                
                # Uniqueness per day check
                day_sub_names = {
                    p.get('subject_name', '').strip().upper() 
                    for p in best_solution 
                    if p.get('section_id') == sec.id and p.get('day') == d
                }
                sub_name_upper = sub.name.strip().upper()
                if sub_name_upper not in ['HOMEROOM', 'BREAK'] and sub_name_upper in day_sub_names:
                    continue
                    
                for t in elig:
                    if t.id not in fp_t_busy: continue
                    
                    used = len(fp_t_busy[t.id][d]) * 5
                    if used + dur_eff > t.max_hours_per_day:
                        continue
                        
                    scan = cfg['start']
                    while scan + dur_eff <= cfg['end']:
                        in_break = any(
                            not (scan + dur_eff <= b_s or scan >= b_e)
                            for b_s, b_e in cfg['breaks'] + cfg.get('blocked_slots', [])
                        )
                        if in_break:
                            scan += 5
                            continue
                            
                        slots = set(range(scan, scan + dur_eff, 5))
                        
                        if not slots.isdisjoint(fp_t_busy[t.id][d]):
                            scan += 5
                            continue
                            
                        # Stay window check
                        if fp_t_busy[t.id][d]:
                            f_s = min(fp_t_busy[t.id][d])
                            l_e = max(fp_t_busy[t.id][d]) + 5
                            span = max(l_e, scan + dur_eff) - min(f_s, scan)
                            if span > t.stay_window_hours:
                                scan += 5
                                continue
                                
                        if not slots.isdisjoint(fp_sec_busy[sec.id][d]):
                            scan += 5
                            continue
                            
                        # Check rooms
                        for rm in c_rooms:
                            if rm.id not in fp_r_busy: continue
                            if not slots.isdisjoint(fp_r_busy[rm.id][d]):
                                continue
                                
                            # We found a valid slot!
                            valid_placements_found.append({
                                'day': d, 'start': min_to_time(scan), 'end': min_to_time(scan + dur_eff),
                                'teacher': t.name, 'room': rm.name
                            })
                            
                        scan += 5
            
            if valid_placements_found:
                print(f"  RESULT: ALGORITHMICALLY ABANDONED")
                print(f"  Valid Placements Found: {len(valid_placements_found)}")
                for vp in valid_placements_found[:5]:
                    print(f"    - {vp['day']} {vp['start']}-{vp['end']} | Teacher: {vp['teacher']} | Room: {vp['room']}")
                algorithmically_abandoned += 1
            else:
                print(f"  RESULT: TRULY IMPOSSIBLE (No valid teacher-room-timeslot combination exists)")
                truly_impossible += 1
                
        print("\n========================================")
        print("SUMMARY")
        print("========================================")
        print(f"Truly Impossible         : {truly_impossible}")
        print(f"Algorithmically Abandoned: {algorithmically_abandoned}")
        
if __name__ == '__main__':
    run_verification()
