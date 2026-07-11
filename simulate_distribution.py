import os
import math
from app import app
from models import Section, Subject, Setting

def time_to_min(t_str):
    if not isinstance(t_str, str): return t_str
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def get_section_shift_local(dept, grade_level):
    if dept == 'JHS':
        return 'AM' if grade_level in [7, 8] else 'PM'
    elif dept == 'SHS':
        return 'WD'
    return 'WD'

app.app_context().push()
settings = {s.key: s.value for s in Setting.query.all()}

def process_section_type(name, dept, shift_target):
    # Find a matching section
    target_sec = None
    for sec in Section.query.filter_by(department=dept).all():
        shift = get_section_shift_local(sec.department, sec.grade_level)
        if shift == shift_target:
            target_sec = sec
            break
            
    if not target_sec:
        print(f"Could not find section for {name}")
        return

    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    daily_cap = {}
    weekly_cap = 0
    special_mode_slots = 0
    
    # Calculate capacities
    for day in days:
        is_special = (settings.get('special_mode_day') == day)
        if dept == 'JHS':
            if shift_target == 'AM':
                start_str = settings.get('jhs_special_am_start' if is_special else 'jhs_am_start', '05:45')
                end_str = settings.get('jhs_special_am_end' if is_special else 'jhs_am_end', '11:50')
                break_mins = 15
            else:
                start_str = settings.get('jhs_special_pm_start' if is_special else 'jhs_pm_start', '12:00')
                end_str = settings.get('jhs_special_pm_end' if is_special else 'jhs_pm_end', '18:05')
                break_mins = 15
        else: # SHS
            start_str = settings.get('shs_special_start' if is_special else 'shs_start', '07:00')
            end_str = settings.get('shs_special_end' if is_special else 'shs_end', '17:00')
            break_mins = 30 # let's just use 30
            
        start_min = time_to_min(start_str)
        end_min = time_to_min(end_str)
        day_mins = end_min - start_min - break_mins
        
        # Calculate slots
        sub_dur = 60 if dept == 'SHS' else 50
        slots = int(day_mins / sub_dur)
        
        if is_special:
            special_mode_slots += slots
        daily_cap[day] = slots
        weekly_cap += slots
        
    reqs = target_sec.requirements if hasattr(target_sec, 'requirements') else []
    if not reqs:
        reqs = Subject.query.filter_by(grade_level=target_sec.grade_level, department=target_sec.department).all()

    pinned_slots = 0
    total_meetings = 0
    
    for r in reqs:
        sub = r.subject if hasattr(r, 'subject') else r
        meetings = getattr(sub, 'meetings_per_week', getattr(r, 'meetings_per_week', 0))
        total_meetings += meetings
        if getattr(sub, 'pinned_day', None):
            pinned_slots += meetings

    remaining_meetings = total_meetings - pinned_slots - special_mode_slots
    remaining_free_slots = weekly_cap - total_meetings
    
    print(f"--- {name} (Section: {target_sec.name}) ---")
    print(f"Weekly Capacity: {weekly_cap}")
    print(f"Required Meetings: {total_meetings}")
    print(f"Minus Pinned Subjects: {pinned_slots}")
    print(f"Minus Special Mode Slots: {special_mode_slots}")
    print(f"Remaining Meetings to distribute: {remaining_meetings}")
    print(f"Remaining Free Slots: {remaining_free_slots}")
    print("")
    
    print("Expected Daily Target Distribution (ceil formula):")
    
    D = remaining_meetings
    ideal_dist = {}
    
    for i, day in enumerate(days):
        remaining_days = len(days) - i
        target = math.ceil(D / remaining_days) if remaining_days > 0 else D
        # ensure we don't exceed daily cap
        target = min(target, daily_cap[day]) 
        ideal_dist[day] = target
        D -= target
        
    for day in days:
        print(f"{day[:3]} {ideal_dist[day]} (Cap: {daily_cap[day]}, Free: {daily_cap[day] - ideal_dist[day]})")
    print("\n")

process_section_type("JHS AM", "JHS", "AM")
process_section_type("JHS PM", "JHS", "PM")
process_section_type("SHS Whole Day", "SHS", "WD")
