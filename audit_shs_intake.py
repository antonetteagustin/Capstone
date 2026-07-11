import sys
import json
from app import app
from models import Subject, Section, Teacher

app.app_context().push()

print("--- 1. SHS DATA LOADING CHECK ---")
all_shs_subjects = Subject.query.filter_by(department='SHS').all()
target_sections = Section.query.filter_by(department='SHS').all()

print(f"Total SHS subjects in DB: {len(all_shs_subjects)}")
print(f"Target SHS Sections: {len(target_sections)}")
for sec in target_sections[:3]:
    sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
    print(f"  - [{sec.id}] {sec.name} | Grade {sec.grade_level} | Track: '{sec_track_str}'")

print("\\n--- 2. FILTER PIPELINE AUDIT ---")
active_semester = "SEM1"
try:
    with open('curriculum_config.json', 'r') as f:
        curriculum_config = json.load(f)
    sem1_ids = set(curriculum_config.get("SHS", {}).get("SEM1", []))
    sem2_ids = set(curriculum_config.get("SHS", {}).get("SEM2", []))
except Exception as e:
    sem1_ids = set()
    sem2_ids = set()

def check_subject_semester(sub, active_sem):
    if sub.department != 'SHS': 
        return True, None
    if getattr(sub, 'meetings_per_week', 1) == 0:
        return True, None
    if sub.id not in sem1_ids and sub.id not in sem2_ids:
        return False, f"MISSING"
    if active_sem == "SEM1" and sub.id in sem1_ids:
        return True, None
    if active_sem == "SEM2" and sub.id in sem2_ids:
        return True, None
    return False, None

def gl_match(req, act):
    if req is None or act is None: return False
    target_gl_str = str(req).strip()
    if target_gl_str == '': return True
    reqs = [r.strip() for r in str(act).split(',')]
    if "ALL JHS" in str(target_gl_str).upper() and str(req) in ['7', '8', '9', '10']: return True
    if "ALL SHS" in str(target_gl_str).upper() and str(req) in ['11', '12']: return True
    return target_gl_str in reqs

def track_match(sec_track, sub_track):
    if not sec_track or str(sec_track).strip() == '': return True
    if not sub_track or str(sub_track).strip() == '': return True
    if str(sub_track).strip().upper() == 'CORE': return True
    allowed_tracks = [t.strip().upper() for t in str(sub_track).split(',')]
    return str(sec_track).strip().upper() in allowed_tracks

subject_pools = {}
for sec in target_sections:
    reqs = []
    for sub in all_shs_subjects:
        if sub.department == 'SHS':
            is_valid, err = check_subject_semester(sub, active_semester)
            if not is_valid:
                continue
            if gl_match(sec.grade_level, sub.grade_level):
                sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
                sub_track_str = ','.join([t.name for t in getattr(sub, 'tracks', [])]) if getattr(sub, 'tracks', None) else ''
                if track_match(sec_track_str, sub_track_str):
                    reqs.append(sub)
    subject_pools[sec.id] = reqs

print("\\n--- 3. GENERATION INPUT VERIFICATION ---")
for sec in target_sections:
    subs = subject_pools.get(sec.id, [])
    sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
    print(f"Section {sec.name} (Grade {sec.grade_level}, Track: {sec_track_str}) Pool Size: {len(subs)}")
    for s in subs:
        print(f"    -> {s.name} (Track: {getattr(s, 'track', '')})")

print("\\n--- 4. FAILURE POINT IDENTIFICATION ---")
for sec in target_sections[:2]:
    for sub in all_shs_subjects:
        if gl_match(sec.grade_level, sub.grade_level):
            is_valid, err = check_subject_semester(sub, active_semester)
            if is_valid:
                sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
                sub_track_str = ','.join([t.name for t in getattr(sub, 'tracks', [])]) if getattr(sub, 'tracks', None) else ''
                if not track_match(sec_track_str, sub_track_str):
                    print(f"Track mismatch for {sec.name} ({sec_track_str}) vs {sub.name} ({sub_track_str})")

