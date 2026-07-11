import io
import csv
import zipfile
import json
from collections import defaultdict
from models import Teacher, Classroom, Section, Subject, Setting
from constraints import gl_match, track_match

def get_setting(key, default):
    s = Setting.query.filter_by(key=key).first()
    return s.value if s else default


def get_section_day_config(sec, day):
    # Copied from scheduler.py to ensure consistent load calculations
    gl = str(sec.grade_level)
    def time_to_min(t_str):
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
    
    jhs_pm = get_setting(f'jhs_pm_grade_{gl}', 'inactive') in ['active', 'on']
    shs_pm = get_setting(f'shs_pm_grade_{gl}', 'inactive') in ['active', 'on']
    
    if sec.department == 'JHS':
        is_pm = jhs_pm
        prefix = 'jhs_pm' if is_pm else 'jhs_am'
    else:
        is_pm = shs_pm
        prefix = 'shs_pm' if is_pm else 'shs_am'
        
    s_t = time_to_min(get_setting(f'{prefix}_start', '12:30' if is_pm else '07:00'))
    e_t = time_to_min(get_setting(f'{prefix}_end', '18:30' if is_pm else '12:00'))
    
    def parse_breaks(b_str):
        if not b_str: return []
        res = []
        for b in b_str.split(','):
            try:
                st, en = b.split('-')
                res.append((time_to_min(st.strip()), time_to_min(en.strip())))
            except: pass
        return res
    
    brks = parse_breaks(get_setting(f'{prefix}_breaks', ''))
    
    extra = get_setting(f'{sec.department.lower()}_special_subject', '')
    spec_dur = int(get_setting(f'{sec.department.lower()}_special_duration', '40'))
    spec_days = [d.strip() for d in get_setting(f'{sec.department.lower()}_special_days', '').split(',')]
    
    return {
        'start': s_t,
        'end': e_t,
        'breaks': brks,
        'is_pm': is_pm,
        'is_special': bool(extra and day in spec_days),
        'extra_sub': extra,
        'spec_dur': spec_dur
    }

def generate_teacher_mapping_audit():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Section', 'Department', 'Grade', 'Subject', 'Eligible Teachers'])
    
    teachers = Teacher.query.all()
    sections = Section.query.all()
    subjects = Subject.query.all()
    
    for sec in sections:
        # Get requirements
        sec_subs = []
        if sec.department == 'JHS':
            reqs = get_setting(f'jhs_req_grade_{sec.grade_level}', '')
            if reqs:
                for req in reqs.split(','):
                    try:
                        n, d, f = req.split(':')
                        s_obj = next((s for s in subjects if s.name.strip() == n.strip() and s.department == 'JHS'), None)
                        if s_obj:
                            sec_subs.append(s_obj)
                    except: pass
        else:
            sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
            sec_subs = [s for s in subjects if s.department == 'SHS' and s.grade_level == sec.grade_level and (track_match(sec_track_str, ','.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '') or track_match('Core', ','.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else ''))]

        for sub in sec_subs:
            gl_val = str(sec.grade_level)
            subject_qualified = [t for t in teachers if sub.name.strip() in [s_name.strip() for s_name in (t.subjects or '').split(',')]]
            if sub.department == 'SHS':
                eligible = [t for t in subject_qualified if (gl_match(gl_val, t.grade_levels) or t.department == 'Both' or getattr(t, 'is_hybrid', False)) and (t.department in ['SHS', 'Both'] or getattr(t, 'is_hybrid', False))]
            else:
                eligible = [t for t in subject_qualified if (gl_match(gl_val, t.grade_levels) or t.department == 'Both') and (t.department in ['JHS', 'Both'])]
            
            if len(eligible) == 0:
                writer.writerow([sec.name, sec.department, sec.grade_level, sub.name, 0])
                
    return output.getvalue()

def generate_room_coverage_audit():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Department', 'Shift', 'Sections Count', 'Rooms Available', 'Status'])
    
    sections = Section.query.all()
    classrooms = Classroom.query.all()
    
    jhs_am_secs = sum(1 for s in sections if s.department == 'JHS' and not get_setting(f'jhs_pm_grade_{s.grade_level}', 'inactive') in ['active', 'on'])
    jhs_pm_secs = sum(1 for s in sections if s.department == 'JHS' and get_setting(f'jhs_pm_grade_{s.grade_level}', 'inactive') in ['active', 'on'])
    shs_am_secs = sum(1 for s in sections if s.department == 'SHS' and not get_setting(f'shs_pm_grade_{s.grade_level}', 'inactive') in ['active', 'on'])
    shs_pm_secs = sum(1 for s in sections if s.department == 'SHS' and get_setting(f'shs_pm_grade_{s.grade_level}', 'inactive') in ['active', 'on'])
    
    jhs_rooms = sum(1 for r in classrooms if r.building in ['JHS', 'Both'] and r.room_type == 'Room')
    shs_rooms = sum(1 for r in classrooms if r.building in ['SHS', 'Both'] and r.room_type == 'Room')
    
    def status(secs, rooms):
        return 'OVER_ALLOCATED' if secs > rooms else 'OK'
        
    writer.writerow(['JHS', 'AM', jhs_am_secs, jhs_rooms, status(jhs_am_secs, jhs_rooms)])
    writer.writerow(['JHS', 'PM', jhs_pm_secs, jhs_rooms, status(jhs_pm_secs, jhs_rooms)])
    writer.writerow(['SHS', 'AM', shs_am_secs, shs_rooms, status(shs_am_secs, shs_rooms)])
    writer.writerow(['SHS', 'PM', shs_pm_secs, shs_rooms, status(shs_pm_secs, shs_rooms)])
    
    return output.getvalue()

def generate_curriculum_load_audit():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Section', 'Department', 'Grade', 'Required Weekly Mins', 'Available Shift Mins', 'Deficit', 'Status'])
    
    sections = Section.query.all()
    subjects = Subject.query.all()
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    
    for sec in sections:
        total_required = 0
        if sec.department == 'JHS':
            reqs = get_setting(f'jhs_req_grade_{sec.grade_level}', '')
            if reqs:
                for req in reqs.split(','):
                    try:
                        n, d, f = req.split(':')
                        total_required += int(d) * int(f)
                    except: pass
        else:
            sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
            sec_subs = [s for s in subjects if s.department == 'SHS' and s.grade_level == sec.grade_level and (track_match(sec_track_str, ','.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '') or track_match('Core', ','.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else ''))]
            for s in sec_subs:
                total_required += s.duration_mins * s.meetings_per_week
                
        total_available = 0
        for d in days:
            cfg_t = get_section_day_config(sec, d)
            b_mins = sum((b_e - b_s) for b_s, b_e in cfg_t['breaks'])
            total_available += (cfg_t['end'] - cfg_t['start']) - b_mins
            
        if total_required > total_available:
            writer.writerow([sec.name, sec.department, sec.grade_level, total_required, total_available, total_required - total_available, 'OVERCAPACITY'])
        else:
            writer.writerow([sec.name, sec.department, sec.grade_level, total_required, total_available, 0, 'OK'])
            
    return output.getvalue()

def generate_teacher_utilization_audit():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Teacher Name', 'Department', 'Max Weekly Mins', 'Theoretical Assigned Mins', 'Status'])
    
    teachers = Teacher.query.all()
    sections = Section.query.all()
    subjects = Subject.query.all()
    
    # Calculate theoretical assigned mins by assuming perfectly distributed load among eligible teachers
    assigned_mins = defaultdict(float)
    
    for sec in sections:
        sec_subs = []
        if sec.department == 'JHS':
            reqs = get_setting(f'jhs_req_grade_{sec.grade_level}', '')
            if reqs:
                for req in reqs.split(','):
                    try:
                        n, d, f = req.split(':')
                        s_obj = next((s for s in subjects if s.name.strip() == n.strip() and s.department == 'JHS'), None)
                        if s_obj:
                            sec_subs.append((s_obj, int(f)))
                    except: pass
        else:
            sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
            for s in [s for s in subjects if s.department == 'SHS' and s.grade_level == sec.grade_level and (track_match(sec_track_str, ','.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '') or track_match('Core', ','.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else ''))]:
                sec_subs.append((s, s.meetings_per_week))

        for sub, freq in sec_subs:
            gl_val = str(sec.grade_level)
            subject_qualified = [t for t in teachers if sub.name.strip() in [s_name.strip() for s_name in (t.subjects or '').split(',')]]
            if sub.department == 'SHS':
                eligible = [t for t in subject_qualified if (gl_match(gl_val, t.grade_levels) or t.department == 'Both' or getattr(t, 'is_hybrid', False)) and (t.department in ['SHS', 'Both'] or getattr(t, 'is_hybrid', False))]
            else:
                eligible = [t for t in subject_qualified if (gl_match(gl_val, t.grade_levels) or t.department == 'Both') and (t.department in ['JHS', 'Both'])]
            
            if eligible:
                mins_per_teacher = (sub.duration_mins * freq) / len(eligible)
                for t in eligible:
                    assigned_mins[t.id] += mins_per_teacher
                    
    for t in teachers:
        max_weekly_mins = t.max_hours_per_day * 5
        theo_mins = assigned_mins.get(t.id, 0)
        status = 'BOTTLENECK' if theo_mins > max_weekly_mins else ('UNDERUTILIZED' if theo_mins == 0 else 'OK')
        writer.writerow([t.name, t.department, max_weekly_mins, round(theo_mins, 2), status])
        
    return output.getvalue()

def generate_all_audits_zip():
    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('missing_teacher_map_report.csv', generate_teacher_mapping_audit())
        zf.writestr('room_coverage_report.csv', generate_room_coverage_audit())
        zf.writestr('curriculum_overload_report.csv', generate_curriculum_load_audit())
        zf.writestr('teacher_utilization_report.csv', generate_teacher_utilization_audit())
    mem_zip.seek(0)
    return mem_zip
