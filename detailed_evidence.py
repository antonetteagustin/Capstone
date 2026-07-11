import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, Teacher, Classroom, Section, Subject, Setting
from scheduler import generate_schedule, time_to_min, min_to_time

def apply_adviser_rule(eligible, sec):
    # Simplified adviser rule for diagnostic script
    # Real one is more complex, but we'll just check if any teacher is explicitly the adviser
    if not eligible: return []
    adv = next((t for t in eligible if getattr(t, 'adviser_section_id', None) == sec.id), None)
    if adv: return [adv]
    return [t for t in eligible if getattr(t, 'adviser_section_id', None) is None]

def get_teachers_by_sub_gl():
    teachers = Teacher.query.filter_by(is_active=True).all()
    subjects = Subject.query.all()
    res = {sub.id: {str(gl): [] for gl in range(7, 13)} for sub in subjects}
    for t in teachers:
        if not t.is_active or not t.subjects: continue
        t_subs = [s.strip().upper() for s in t.subjects.split(',')]
        t_gls = [g.strip().replace('GRADE', '').strip() for g in (t.grade_levels or '').upper().split(',')]
        for sub in subjects:
            if sub.name.strip().upper() in t_subs:
                for gl in t_gls:
                    if gl in res[sub.id]:
                        res[sub.id][gl].append(t)
    return res

def run():
    with app.app_context():
        success, duration, conflicts, reason, diag = generate_schedule(
            phase='jhs', commit=False, mode='GENERATION', 
            ignore_db_state=True, stop_check=lambda: False
        )
        
        audit = diag.get('curriculum_audit', [])
        unres = [r for r in audit if r.get('deficit', 0) > 0]
        
        if not unres:
            print("No deficits. Run again.")
            return
            
        best_sol = diag.get('best_solution', [])
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
        
        t_busy = {}
        r_busy = {}
        sec_busy = {}
        
        for p in best_sol:
            s = time_to_min(p['start'])
            e = time_to_min(p['end'])
            slots = set(range(s, e, 5))
            
            tid = p.get('teacher_id')
            if tid:
                t_busy.setdefault(tid, {d: set() for d in days})[p['day']].update(slots)
                
            rid = p.get('room_id')
            if rid:
                r_busy.setdefault(rid, {d: set() for d in days})[p['day']].update(slots)
                
            sid = p.get('section_id')
            if sid:
                sec_busy.setdefault(sid, {d: set() for d in days})[p['day']].update(slots)
                
        t_by_sub_gl = get_teachers_by_sub_gl()
        
        for r in unres:
            sec = Section.query.filter_by(name=r['section']).first()
            sub = Subject.query.filter_by(name=r['subject']).first()
            
            print(f"\n{'='*60}")
            print(f"DEFICIT EVIDENCE: {sec.name} -> {sub.name}")
            print(f"Required: {r['required']} | Generated: {r['actual']} | Missing: {r['deficit']}")
            print(f"{'='*60}")
            
            elig_raw = t_by_sub_gl.get(sub.id, {}).get(str(sec.grade_level), [])
            elig = apply_adviser_rule(elig_raw, sec)
            print(f"\nAssigned Teacher Candidates ({len(elig)}):")
            for t in elig:
                print(f"  - {t.name} (Max hrs: {t.max_hours_per_day})")
                
            is_lab = getattr(sub, 'requires_lab', False)
            lab_room_id = getattr(sub, 'lab_room_id', None)
            if is_lab:
                if lab_room_id:
                    c_rooms = Classroom.query.filter_by(id=lab_room_id).all()
                else:
                    c_rooms = Classroom.query.filter(Classroom.room_type == 'Laboratory', Classroom.building.in_([sec.department, 'Both'])).all()
            else:
                c_rooms = Classroom.query.filter_by(id=sec.room_id).all() if sec.room_id else []
                
            print(f"\nAvailable Rooms ({len(c_rooms)}):")
            for rm in c_rooms:
                print(f"  - {rm.name} ({rm.room_type})")
                
            print("\nDetailed Remaining Capacity Analysis:")
            for d in days:
                print(f"\n  --- {d.upper()} ---")
                
                # Section free time (approx assuming 07:00 to 17:00 available range)
                # Just show what's busy
                s_b = sec_busy.get(sec.id, {}).get(d, set())
                s_free = sorted(list(set(range(time_to_min('06:00'), time_to_min('18:00'), 5)) - s_b))
                
                # Group free slots into blocks
                def group_blocks(slots):
                    if not slots: return []
                    blocks = []
                    curr_start = slots[0]
                    curr_end = slots[0] + 5
                    for s in slots[1:]:
                        if s == curr_end:
                            curr_end += 5
                        else:
                            blocks.append((curr_start, curr_end))
                            curr_start = s
                            curr_end = s + 5
                    blocks.append((curr_start, curr_end))
                    return [f"{min_to_time(bs)}-{min_to_time(be)}" for bs, be in blocks]
                
                print(f"  Section {sec.name} Free Blocks: {', '.join(group_blocks(s_free)) if s_free else 'NONE'}")
                
                for t in elig:
                    tb = t_busy.get(t.id, {}).get(d, set())
                    t_free = sorted(list(set(range(time_to_min('06:00'), time_to_min('18:00'), 5)) - tb))
                    used_hrs = (len(tb) * 5) / 60.0
                    span_hrs = 0
                    if tb:
                        span_hrs = (max(tb) + 5 - min(tb)) / 60.0
                    print(f"    Teacher {t.name} Free: {', '.join(group_blocks(t_free)) if t_free else 'NONE'} | Used: {used_hrs:.1f}/{t.max_hours_per_day}h | Span: {span_hrs:.1f}/{t.stay_window_hours}h")

                    
                for rm in c_rooms:
                    rb = r_busy.get(rm.id, {}).get(d, set())
                    r_free = sorted(list(set(range(time_to_min('06:00'), time_to_min('18:00'), 5)) - rb))
                    print(f"    Room {rm.name} Free Blocks: {', '.join(group_blocks(r_free)) if r_free else 'NONE'}")

if __name__ == '__main__':
    run()
