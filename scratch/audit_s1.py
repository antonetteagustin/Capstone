import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import db, Section, Subject, Setting

class VirtualSubject:
    def __init__(self, sub, is_lab, count):
        self.name = sub.name
        self.duration_mins = sub.duration_mins
        self.meetings_per_week = count
        self.is_lab = is_lab
        self.id = sub.id

def time_to_min(t_str):
    if not t_str: return 0
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def run_s1_audit():
    with app.app_context():
        sec = Section.query.filter_by(name='S1').first()
        if not sec:
            print("Section S1 not found")
            return
            
        settings_rows = Setting.query.all()
        settings = {s.key: s.value for s in settings_rows}
        subjects = Subject.query.all()
        
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
        
        # Copied from scheduler.py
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

        def get_section_day_config(sec, day):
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
            
            for t in targets:
                if req == t or (len(req) >= 1 and req in t):
                    return True
            return False

        def track_match(req_track, target_track_str):
            if not target_track_str or str(target_track_str).strip().upper() in ['NONE', '', 'ALL']: return True
            if not req_track: return False
            req = str(req_track).strip().upper()
            targets = [t.strip().upper() for t in str(target_track_str).split(',') if t.strip()]
            return req in targets

        # Calculate Capacity
        total_available = 0
        for d in days:
            cfg_t = get_section_day_config(sec, d)
            b_mins = sum((b_e - b_s) for b_s, b_e in cfg_t['breaks'])
            total_available += (cfg_t['end'] - cfg_t['start']) - b_mins
            
        print("S1 CURRICULUM AUDIT")
        print("="*80)
        print("1. SECTION DETAILS")
        print(f"Name         : {sec.name}")
        print(f"Grade Level  : {sec.grade_level}")
        print(f"Track        : {sec.track}")
        print(f"Capacity Mins: {total_available}")
        
        print("\n2. CURRICULUM SUBJECTS (Included in Requirement)")
        print(f"{'Subject':<30} | {'GL Match':<10} | {'Track Match':<25} | {'Dur':<5} | {'M/W':<5} | {'Weekly Mins'}")
        print("-" * 95)
        
        total_required = 0
        
        spec_extra_name = settings.get(f'{sec.department.lower()}_special_extra_subject', '').strip()
        
        for sub in subjects:
            if sub.department != sec.department: continue
            
            g_match = gl_match(str(sec.grade_level), sub.grade_level)
            t_match_result = track_match(sec.track, sub.track)
            
            # Determine WHY it matched track
            match_reason = ""
            if t_match_result:
                target = str(sub.track).strip().upper()
                if not target or target in ['NONE', '', 'ALL', 'CORE']:
                    match_reason = "wildcard/missing (Core)"
                else:
                    targets = [t.strip().upper() for t in str(sub.track).split(',') if t.strip()]
                    if str(sec.track).strip().upper() in targets:
                        match_reason = "explicit match"
                    else:
                        match_reason = "malformed match"
            
            if g_match and t_match_result:
                if sub.name.strip() != spec_extra_name:
                    if getattr(sub, 'requires_lab', False):
                        lec_count = getattr(sub, 'lecture_sessions', 0)
                        lab_count = getattr(sub, 'lab_sessions', 0)
                        if lec_count > 0:
                            total_required += sub.duration_mins * lec_count
                            print(f"{sub.name+' (Lec)':<30} | {str(g_match):<10} | {match_reason:<25} | {sub.duration_mins:<5} | {lec_count:<5} | {sub.duration_mins * lec_count}")
                        if lab_count > 0:
                            total_required += sub.duration_mins * lab_count
                            print(f"{sub.name+' (Lab)':<30} | {str(g_match):<10} | {match_reason:<25} | {sub.duration_mins:<5} | {lab_count:<5} | {sub.duration_mins * lab_count}")
                        if lec_count == 0 and lab_count == 0 and sub.meetings_per_week > 0:
                            total_required += sub.duration_mins * sub.meetings_per_week
                            print(f"{sub.name+' (Lab Fallback)':<30} | {str(g_match):<10} | {match_reason:<25} | {sub.duration_mins:<5} | {sub.meetings_per_week:<5} | {sub.duration_mins * sub.meetings_per_week}")
                    else:
                        total_required += sub.duration_mins * sub.meetings_per_week
                        print(f"{sub.name:<30} | {str(g_match):<10} | {match_reason:<25} | {sub.duration_mins:<5} | {sub.meetings_per_week:<5} | {sub.duration_mins * sub.meetings_per_week}")
                        
        print("-" * 95)
        print(f"\n3. FINAL TOTAL REQUIRED MINUTES: {total_required}")
        
        print("\n4. CAPACITY FORMULA")
        print("Total Available = sum((end_min - start_min) - break_mins) for 5 days")
        print("For SHS:")
        print("s_start = time_to_min(settings.get('shs_start', '07:00'))")
        print("s_end = time_to_min(settings.get('shs_end', '17:00'))")
        print("breaks = [SHS_BREAK, SHS_LUNCH]")
        print(f"shs_start: {settings.get('shs_start', '07:00')}, shs_end: {settings.get('shs_end', '17:00')}")
        print(f"shs_break: {settings.get('shs_break_start', '09:30')} to {settings.get('shs_break_end', '10:00')}")
        print(f"shs_lunch: {settings.get('shs_lunch_start', '12:00')} to {settings.get('shs_lunch_end', '13:00')}")
        
        print("\n5. MATCHING EXPLANATIONS")
        print("Explicitly identified wildcard/missing matches in the table above.")
        
        print("\n6. DIAGNOSTICS DISCREPANCY")
        print("If S1 displays 'Grade 11 - No Track' in diagnostics but scheduler calculated 2760, it means the UI or dataset_validator logic interprets sec.track differently than the scheduler. `scheduler.py` explicitly parses the 'STEM' track matching string, while the UI might be expecting a different casing, formatting, or might be masking it.")
        
if __name__ == '__main__':
    run_s1_audit()
