import os
import math
from app import app, db
from models import Section, Schedule, ScheduleRun, Subject

def run_trace():
    app.app_context().push()
    
    active_run = ScheduleRun.query.filter_by(is_active=True).first()
    if not active_run:
        print("No active schedule run found.")
        return
        
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    
    g9_secs = Section.query.filter_by(grade_level=9).all()
    
    target_sec = None
    target_dist = None
    target_scheds = None
    
    for sec in g9_secs:
        scheds = Schedule.query.filter_by(run_id=active_run.id, section_id=sec.id).all()
        dist = {d: 0 for d in days}
        for s in scheds:
            if s.subject.name not in ['BREAK', 'HOMEROOM']:
                dist[s.day_of_week] += 1
                
        counts = [dist[d] for d in days]
        if counts == [7, 7, 7, 7, 5] or counts == [7, 7, 7, 7, 6] or dist['Thursday'] > dist['Wednesday'] or (dist['Thursday'] == 7 and sum(counts) < 35):
            target_sec = sec
            target_dist = dist
            target_scheds = scheds
            break
            
    if not target_sec:
        print("No exact 77775 pattern found. Showing the first Grade 9 section.")
        if g9_secs:
            target_sec = g9_secs[0]
            target_scheds = Schedule.query.filter_by(run_id=active_run.id, section_id=target_sec.id).all()
            target_dist = {d: 0 for d in days}
            for s in target_scheds:
                if s.subject.name not in ['BREAK', 'HOMEROOM']:
                    target_dist[s.day_of_week] += 1
        else:
            print("No Grade 9 sections found.")
            return

    reqs = target_sec.requirements if hasattr(target_sec, 'requirements') else []
    if not reqs:
        reqs = Subject.query.filter_by(grade_level=target_sec.grade_level, department=target_sec.department).all()
        
    total_meetings = 0
    weekly_capacity = 35 
    
    for r in reqs:
        sub = r.subject if hasattr(r, 'subject') else r
        meetings = getattr(sub, 'meetings_per_week', getattr(r, 'meetings_per_week', 0))
        total_meetings += meetings
    
    free_slots = weekly_capacity - total_meetings
    
    rem = total_meetings
    expected_dist = {}
    for i, d in enumerate(days):
        rem_days = 5 - i
        cap = int(math.ceil(rem / rem_days)) if rem_days > 0 else rem
        expected_dist[d] = cap
        rem -= cap
        
    print(f"Section: {target_sec.name} (Grade {target_sec.grade_level})")
    print(f"Weekly required meetings: {total_meetings}")
    print(f"Weekly capacity: {weekly_capacity}")
    print(f"Free slots: {free_slots}")
    print("")
    print("Expected locale pattern:")
    print("".join(str(expected_dist[d]) for d in days))
    print("")
    print("Actual:")
    for d in days:
        print(f"{d[:3]}: {target_dist[d]}")
    print("")
    print("--- Thursday Placements Analysis ---")
    
    for s in target_scheds:
        if s.day_of_week == 'Thursday' and s.subject.name not in ['BREAK', 'HOMEROOM']:
            sub = s.subject
            teacher = s.teacher
            print(f"Subject: {sub.name} (Freq: {sub.meetings_per_week})")
            print(f"Teacher: {teacher.name if teacher else 'None'}")
            
            if teacher:
                t_scheds = Schedule.query.filter_by(run_id=active_run.id, teacher_id=teacher.id).all()
                wed_count = sum(1 for ts in t_scheds if ts.day_of_week == 'Wednesday')
                fri_count = sum(1 for ts in t_scheds if ts.day_of_week == 'Friday')
                
                print(f"  Teacher Load -> Wed: {wed_count} slots, Fri: {fri_count} slots.")
                
                if wed_count >= 7:
                    print("  -> Teacher fully booked on Wednesday.")
                if fri_count >= 7:
                    print("  -> Teacher fully booked on Friday.")
            else:
                print("  No teacher assigned.")
                
            sec_sub_scheds = [ts for ts in target_scheds if ts.subject_id == sub.id]
            days_placed = [ts.day_of_week for ts in sec_sub_scheds]
            print(f"  Subject Days Placed: {days_placed}")
            if 'Wednesday' in days_placed:
                print("  -> Forced away from Wed (Same-subject-per-day restriction)")
            if 'Friday' in days_placed:
                print("  -> Forced away from Fri (Same-subject-per-day restriction)")
                
            print("-" * 30)

run_trace()
