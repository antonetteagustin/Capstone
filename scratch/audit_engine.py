import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import db, Section, Subject, Setting
from dataset_validator import _shift_capacity as diag_shift_capacity, _gl_match as diag_gl_match

def time_to_min(t_str):
    if not t_str: return 0
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def run_audit():
    with app.app_context():
        sections = Section.query.all()
        subjects = Subject.query.all()
        settings_rows = Setting.query.all()
        settings = {s.key: s.value for s in settings_rows}

        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']

        class VirtualSubjectMock:
            def __init__(self, sub, is_lab, count):
                self.name = sub.name
                self.duration_mins = sub.duration_mins
                self.meetings_per_week = count
                self.is_lab = is_lab

        print("Strict Forensic Audit of Diagnostics Engine (dataset_validator) vs Scheduler")
        print("="*120)
        print(f"{'Section Name':<25} | {'Diag Req':<8} | {'Diag Cap':<8} | {'Diag Slk':<8} | {'Diag Over':<9} | {'Sched Req':<9} | {'Sched Cap':<9} | {'Sched Slk':<9} | {'Sched Feas':<10}")
        print("-" * 120)

        mismatches = []

        sh_breaks = {
            'JHS_AM': (time_to_min(settings.get('jhs_am_break_start', '09:00')), time_to_min(settings.get('jhs_am_break_end', '09:30'))),
            'JHS_PM': (time_to_min(settings.get('jhs_pm_break_start', '15:00')), time_to_min(settings.get('jhs_pm_break_end', '15:30'))),
            'SHS_BREAK': (time_to_min(settings.get('shs_break_start', '09:30')), time_to_min(settings.get('shs_break_end', '10:00'))),
            'SHS_LUNCH': (time_to_min(settings.get('shs_lunch_start', '12:00')), time_to_min(settings.get('shs_lunch_end', '13:00'))),
            'JHS_AM_SPECIAL': (time_to_min(settings.get('jhs_am_special_break_start', '08:40')), time_to_min(settings.get('jhs_am_special_break_end', '09:10'))),
            'JHS_PM_SPECIAL': (time_to_min(settings.get('jhs_pm_special_break_start', '14:40')), time_to_min(settings.get('jhs_pm_special_break_end', '15:10'))),
            'SHS_SPECIAL': (time_to_min(settings.get('shs_special_break_start', '09:30')), time_to_min(settings.get('shs_special_break_end', '10:00'))),
            'SHS_SPECIAL_LUNCH': (time_to_min(settings.get('shs_special_lunch_start', '12:00')), time_to_min(settings.get('shs_special_lunch_end', '13:00')))
        }

        def sched_get_section_day_config(sec, day):
            dept = sec.department
            spec_enabled = settings.get(f'{dept.lower()}_special_enabled') == 'yes'
            spec_days = settings.get(f'{dept.lower()}_special_days', '').split(',')
            is_special_day = spec_enabled and day in spec_days
            
            if sec.department == 'SHS':
                s_start = time_to_min(settings.get('shs_start', '07:00'))
                s_end = time_to_min(settings.get('shs_end', '17:00'))
                if is_special_day:
                    breaks = [sh_breaks['SHS_SPECIAL'], sh_breaks['SHS_SPECIAL_LUNCH']]
                else:
                    breaks = [sh_breaks['SHS_BREAK'], sh_breaks['SHS_LUNCH']]
            else:
                gl_clean = str(sec.grade_level).upper().replace('GRADE', '').strip()
                is_am_sec = settings.get(f'jhs_am_grade_{gl_clean}') in ['active', 'on']
                is_pm_sec = settings.get(f'jhs_pm_grade_{gl_clean}') in ['active', 'on']
                
                if is_pm_sec and not is_am_sec:
                    s_start = time_to_min(settings.get('jhs_pm_start', '12:00'))
                    s_end = time_to_min(settings.get('jhs_pm_end', '18:00'))
                    breaks = [sh_breaks['JHS_PM_SPECIAL'] if is_special_day else sh_breaks['JHS_PM']]
                else:
                    s_start = time_to_min(settings.get('jhs_am_start', '06:00'))
                    s_end = time_to_min(settings.get('jhs_am_end', '12:00'))
                    breaks = [sh_breaks['JHS_AM_SPECIAL'] if is_special_day else sh_breaks['JHS_AM']]
            spec_dur = int(settings.get(f'{dept.lower()}_special_duration', '40')) if spec_enabled else None
            extra_sub = settings.get(f'{dept.lower()}_special_extra_subject', '').strip() if spec_enabled else None
            
            return {
                'start': s_start, 'end': s_end, 'breaks': breaks,
                'is_special': is_special_day, 'spec_dur': spec_dur, 'extra_sub': extra_sub
            }

        def sched_gl_match(req_gl, target_gl_str):
            if not target_gl_str: return True
            def norm(g): 
                if g is None: return ""
                return str(g).strip().upper().replace('GRADE', '').strip()
            req = norm(req_gl)
            if not req: return True
            targets = [norm(g) for g in str(target_gl_str).split(',') if norm(g)]
            
            if "ALL JHS" in str(target_gl_str).upper() and req in ['7', '8', '9', '10']: return True
            if "ALL SHS" in str(target_gl_str).upper() and req in ['11', '12']: return True
            
            for t in targets:
                if req == t or (len(req) >= 1 and req in t):
                    return True
            return False

        def sched_track_match(req_track, target_track_str):
            if not target_track_str or str(target_track_str).strip().upper() in ['NONE', '', 'ALL']: return True
            if not req_track: return False
            req = str(req_track).strip().upper()
            targets = [t.strip().upper() for t in str(target_track_str).split(',') if t.strip()]
            return req in targets

        # Create system subjects locally (as scheduler does)
        sched_subjects = list(subjects)
        for dept_code in ['jhs', 'shs']:
            sp_enabled = settings.get(f'{dept_code}_special_enabled') == 'yes'
            sp_name = settings.get(f'{dept_code}_special_extra_subject', '').strip()
            if sp_enabled and sp_name:
                existing = Subject.query.filter_by(name=sp_name, department=dept_code.upper()).first()
                if not existing:
                    new_sub = Subject(
                        name=sp_name, 
                        department=dept_code.upper(), 
                        duration_mins=int(settings.get(f'{dept_code}_special_duration', '40')),
                        meetings_per_week=0,
                        is_system=True
                    )
                    sched_subjects.append(new_sub)

        for sec in sections:
            dept = sec.department
            gl = str(sec.grade_level)
            
            # --- Diagnostics Math (dataset_validator.py) ---
            diag_cap = diag_shift_capacity(settings, dept, gl, days)
            diag_req = 0
            for sub in subjects:
                if sub.department != dept: continue
                if not diag_gl_match(gl, sub.grade_level): continue
                if dept == 'SHS' and sec.track and sub.track:
                    if sub.track.strip().upper() not in [t.strip().upper() for t in sec.track.split(",")]:
                        continue
                diag_req += sub.duration_mins * sub.meetings_per_week

            diag_slack = diag_cap - diag_req
            diag_over = diag_req > diag_cap

            # --- Scheduler Math ---
            sched_cap = 0
            for d in days:
                cfg = sched_get_section_day_config(sec, d)
                b_mins = sum([(b_e - b_s) for b_s, b_e in cfg['breaks']])
                shift_len = (cfg['end'] - cfg['start']) - b_mins
                sched_cap += max(0, shift_len)
                
            sched_reqs = []
            spec_extra_name = settings.get(f'{dept.lower()}_special_extra_subject', '').strip()
            
            for sub in sched_subjects:
                if sub.department == dept:
                    if sched_gl_match(sec.grade_level, sub.grade_level):
                        if dept != 'SHS' or sched_track_match(sec.track, sub.track):
                            if sub.name.strip() != spec_extra_name:
                                if getattr(sub, 'requires_lab', False):
                                    lec_count = getattr(sub, 'lecture_sessions', 0)
                                    lab_count = getattr(sub, 'lab_sessions', 0)
                                    if lec_count > 0:
                                        sched_reqs.append(VirtualSubjectMock(sub, False, lec_count))
                                    if lab_count > 0:
                                        sched_reqs.append(VirtualSubjectMock(sub, True, lab_count))
                                    if lec_count == 0 and lab_count == 0 and sub.meetings_per_week > 0:
                                        sched_reqs.append(VirtualSubjectMock(sub, True, sub.meetings_per_week))
                                else:
                                    sched_reqs.append(sub)
                                    
            sched_req = sum([r.duration_mins * r.meetings_per_week for r in sched_reqs])
            sched_slack = sched_cap - sched_req
            sched_feas = sched_req <= sched_cap
            
            print(f"{sec.name:<25} | {diag_req:<8} | {diag_cap:<8} | {diag_slack:<8} | {str(diag_over):<9} | {sched_req:<9} | {sched_cap:<9} | {sched_slack:<9} | {str(sched_feas):<10}")

            if diag_over and sched_feas:
                mismatches.append({
                    'section': sec.name,
                    'dept': dept,
                    'diag_req': diag_req,
                    'diag_cap': diag_cap,
                    'sched_req': sched_req,
                    'sched_cap': sched_cap
                })

        print("\n\n")
        print("MISMATCHES: Diagnostics says OVERCAPACITY but Scheduler math says FEASIBLE")
        print("="*120)
        if not mismatches:
            print("No mismatches found between Diagnostics logic and Scheduler logic.")
        for m in mismatches:
            print(f"{m['section']} (Dept: {m['dept']}) - Diag: Cap={m['diag_cap']} Req={m['diag_req']} | Sched: Cap={m['sched_cap']} Req={m['sched_req']}")

if __name__ == '__main__':
    run_audit()
