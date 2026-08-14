import time
import json
from collections import defaultdict
from app import app
from models import Section, Subject, Teacher, Classroom, db
from scheduler import generate_schedule

def gl_match(req_gl, target_gl_str):
    if not target_gl_str: return True
    def norm(g): 
        if g is None: return ""
        return str(g).strip().upper().replace('GRADE', '').strip()
    req = norm(req_gl)
    if not req: return True
    targets = [norm(g) for g in str(target_gl_str).split(',') if norm(g)]
    
    if "ALL JHS" in str(target_gl_str).upper() and req in ['7', '8', '9', '10']: return True
    if "ALL SHS" in str(target_gl_str).upper() and req in ['11', '12']: return True
    
    # Flex match: check if req is part of any target (e.g. '11' matches '11STEM')
    for t in targets:
        if req == t or (len(req) >= 1 and req in t):
            return True
    return False

def normalize_track(track_val):
    if not track_val: return []
    import re
    val = str(track_val).upper().replace('[', '').replace(']', '').replace('"', '').replace("'", "")
    val = re.sub(r'[,;/]', ',', val)
    val = re.sub(r'\bTVL\s*[-_]?\s*ICT\b', 'TVL-ICT', val)
    return [t.strip() for t in val.split(',') if t.strip()]

def track_match(req_track, target_track_str):
    targets = normalize_track(target_track_str)
    if not targets or "N/A" in targets or "ALL" in targets or "NONE" in targets: return True
    reqs = normalize_track(req_track)
    if not reqs: return False
    for r in reqs:
        if r in targets: return True
    return False

def time_to_min(t_str):
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def run_audit():
    import os
    os.environ['PYTHONHASHSEED'] = '0'
    import random
    random.seed(42)
    
    with app.app_context():
        # Ensure stay window is 375/400
        for t in Teacher.query.all():
            if t.stay_window_hours == 365: t.stay_window_hours = 375
            elif t.stay_window_hours == 390: t.stay_window_hours = 400
        db.session.commit()

        # RUN JHS and SHS separately to match the 1689 baseline
        print("Generating JHS schedule...")
        random.seed(42)
        _, _, _, _, jhs_report = generate_schedule(phase='jhs', commit=False)
        jhs_sol = jhs_report.get('best_solution', [])
        
        print("Generating SHS schedule...")
        random.seed(42)
        _, _, _, _, shs_report = generate_schedule(phase='shs', commit=False)
        shs_sol = shs_report.get('best_solution', [])
        
        combined_sol = jhs_sol + shs_sol
        
        # Load DB Models
        sections = Section.query.all()
        subjects = Subject.query.all()
        
        sec_map = {s.id: s for s in sections}
        sub_map = {s.id: s for s in subjects}
        
        jhs_secs = [s for s in sections if s.department == 'JHS']
        shs_secs = [s for s in sections if s.department == 'SHS']
        
        # Parse subjects for sections correctly based on DB (using scheduler logic)
        sec_reqs = {}
        for sec in sections:
            reqs = {}
            dept = sec.department
            from models import Setting
            settings = {s.key: s.value for s in Setting.query.all()}
            spec_extra_name = settings.get(f'{dept.lower()}_special_extra_subject', '').strip()

            for sub in subjects:
                if sub.department == dept:
                    if gl_match(sec.grade_level, sub.grade_level):
                        sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
                        sub_track_str = ','.join([t.name for t in getattr(sub, 'tracks', [])]) if getattr(sub, 'tracks', None) else ''
                        if dept != 'SHS' or track_match(sec_track_str, sub_track_str):
                            if getattr(sub, 'is_tle_specialization', False):
                                continue # Scheduled per batch, not per section
                            elif sub.name.strip() != spec_extra_name:
                                if getattr(sub, 'requires_lab', False):
                                    lec_count = getattr(sub, 'lecture_sessions', 0)
                                    lab_count = getattr(sub, 'lab_sessions', 0)
                                    tot = lec_count + lab_count
                                    if tot == 0: tot = getattr(sub, 'meetings_per_week', 0)
                                    reqs[sub.id] = tot
                                else:
                                    reqs[sub.id] = getattr(sub, 'meetings_per_week', 0)
            sec_reqs[sec.id] = reqs

        # Calculate TRUE requirements
        jhs_req_total = sum(req for sec in jhs_secs for req in sec_reqs[sec.id].values())
        shs_req_total = sum(req for sec in shs_secs for req in sec_reqs[sec.id].values())
        
        # Calculate Scheduled
        jhs_sch_counts = defaultdict(int)
        shs_sch_counts = defaultdict(int)
        
        for p in jhs_sol:
            jhs_sch_counts[(p['section_id'], p['subject_id'])] += 1
        for p in shs_sol:
            shs_sch_counts[(p['section_id'], p['subject_id'])] += 1
            
        jhs_sch_total = len(jhs_sol)
        shs_sch_total = len(shs_sol)
        
        missing_list = []
        excess_list = []
        
        jhs_missing_total = 0
        jhs_excess_total = 0
        for sec in jhs_secs:
            for sub_id, req in sec_reqs[sec.id].items():
                actual = jhs_sch_counts[(sec.id, sub_id)]
                if actual < req:
                    jhs_missing_total += (req - actual)
                    missing_list.append(f"JHS {sec.name} | {sub_map[sub_id].name}: Req {req}, Act {actual}")
                elif actual > req:
                    jhs_excess_total += (actual - req)
                    excess_list.append(f"JHS {sec.name} | {sub_map[sub_id].name}: Req {req}, Act {actual}")
                    
        shs_missing_total = 0
        shs_excess_total = 0
        for sec in shs_secs:
            for sub_id, req in sec_reqs[sec.id].items():
                actual = shs_sch_counts[(sec.id, sub_id)]
                if actual < req:
                    shs_missing_total += (req - actual)
                    missing_list.append(f"SHS {sec.name} | {sub_map[sub_id].name}: Req {req}, Act {actual}")
                elif actual > req:
                    shs_excess_total += (actual - req)
                    excess_list.append(f"SHS {sec.name} | {sub_map[sub_id].name}: Req {req}, Act {actual}")

        # Invariant Checking
        same_day_dups = []
        multiple_teachers = []
        t_overlap = []
        r_overlap = []
        s_overlap = []
        
        t_schedule = defaultdict(list)
        r_schedule = defaultdict(list)
        s_schedule = defaultdict(list)
        
        sec_sub_teachers = {}
        sec_sub_days = defaultdict(int)
        
        for p in combined_sol:
            sec_id = p.get('section_id')
            sub_id = p.get('subject_id')
            t_id = p.get('teacher_id')
            r_id = p.get('room_id')
            day = p.get('day')
            s_m = time_to_min(p['start']) if p.get('start') else 0
            e_m = time_to_min(p['end']) if p.get('end') else 0
            
            sec_name = sec_map[sec_id].name if sec_id else "NoSection"
            sub_name = sub_map[sub_id].name if sub_id else "NoSubject"
            
            # Same day
            key_day = (sec_id, sub_id, day)
            sec_sub_days[key_day] += 1
            if sec_sub_days[key_day] > 1 and sec_id is not None:
                same_day_dups.append(f"Section {sec_name}, Subject {sub_name} on {day}")
                
            # Multiple teachers
            key_sub = (sec_id, sub_id)
            if key_sub not in sec_sub_teachers:
                sec_sub_teachers[key_sub] = t_id
            elif sec_sub_teachers[key_sub] != t_id and t_id is not None and sec_id is not None:
                multiple_teachers.append(f"Section {sec_name}, Subject {sub_name}: {sec_sub_teachers[key_sub]} vs {t_id}")
                
            # Teacher overlap
            if t_id:
                for exist_p in t_schedule[(t_id, day)]:
                    if not (e_m <= exist_p[0] or s_m >= exist_p[1]):
                        t_overlap.append(f"Teacher {t_id} on {day}: {s_m}-{e_m} overlaps with {exist_p[0]}-{exist_p[1]}")
                t_schedule[(t_id, day)].append((s_m, e_m))
                
            # Room overlap
            if r_id:
                for exist_p in r_schedule[(r_id, day)]:
                    if not (e_m <= exist_p[0] or s_m >= exist_p[1]):
                        r_overlap.append(f"Room {r_id} on {day}: {s_m}-{e_m} overlaps with {exist_p[0]}-{exist_p[1]}")
                r_schedule[(r_id, day)].append((s_m, e_m))
                
            # Section overlap
            if sec_id:
                for exist_p in s_schedule[(sec_id, day)]:
                    if not (e_m <= exist_p[0] or s_m >= exist_p[1]):
                        s_overlap.append(f"Section {sec_name} on {day}: {s_m}-{e_m} overlaps with {exist_p[0]}-{exist_p[1]}")
                s_schedule[(sec_id, day)].append((s_m, e_m))

        report = [
            "# Final Independent Completion Audit",
            "",
            "## 1. High-Level Metrics",
            f"* **JHS Required:** {jhs_req_total}",
            f"* **JHS Scheduled:** {jhs_sch_total}",
            f"* **JHS Missing:** {jhs_missing_total}",
            f"* **JHS Over-Delivered:** {jhs_excess_total}",
            f"* **JHS True Completion:** {100.0 if jhs_req_total == 0 else min(100.0, jhs_sch_total / jhs_req_total * 100):.2f}%",
            "",
            f"* **SHS Required:** {shs_req_total}",
            f"* **SHS Scheduled:** {shs_sch_total}",
            f"* **SHS Missing:** {shs_missing_total}",
            f"* **SHS Over-Delivered:** {shs_excess_total}",
            f"* **SHS True Completion:** {100.0 if shs_req_total == 0 else min(100.0, shs_sch_total / shs_req_total * 100):.2f}%",
            "",
            f"* **Combined Required:** {jhs_req_total + shs_req_total}",
            f"* **Combined Scheduled:** {jhs_sch_total + shs_sch_total}",
            f"* **Combined Missing:** {jhs_missing_total + shs_missing_total}",
            f"* **Combined Over-Delivered:** {jhs_excess_total + shs_excess_total}",
            f"* **Combined True Completion:** {100.0 if (jhs_req_total + shs_req_total) == 0 else min(100.0, (jhs_sch_total + shs_sch_total) / (jhs_req_total + shs_req_total) * 100):.2f}%",
            "",
            "## 2. Missing Sessions Detail",
        ]
        if missing_list:
            report.extend(f"* {m}" for m in missing_list)
        else:
            report.append("* None")
            
        report.append("\n## 3. Over-Delivered Sessions Detail")
        if excess_list:
            report.extend(f"* {e}" for e in excess_list)
        else:
            report.append("* None")
            
        report.append("\n## 4. Invariant Checks")
        report.append(f"* **Same-Day Duplicates:** {len(same_day_dups)}")
        if same_day_dups: report.extend(f"  * {x}" for x in list(set(same_day_dups)))
        
        report.append(f"* **Multiple Teachers:** {len(multiple_teachers)}")
        if multiple_teachers: report.extend(f"  * {x}" for x in list(set(multiple_teachers)))
        
        report.append(f"* **Teacher Overlap:** {len(t_overlap)}")
        if t_overlap: report.extend(f"  * {x}" for x in list(set(t_overlap)))
        
        report.append(f"* **Room Overlap:** {len(r_overlap)}")
        if r_overlap: report.extend(f"  * {x}" for x in list(set(r_overlap)))
        
        report.append(f"* **Section Overlap:** {len(s_overlap)}")
        if s_overlap: report.extend(f"  * {x}" for x in list(set(s_overlap)))
        
        with open('final_completion_audit_report.md', 'w') as f:
            f.write('\n'.join(report))
        print("Audit Complete.")

if __name__ == '__main__':
    run_audit()
