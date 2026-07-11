import json
from collections import defaultdict
import app
from scheduler import generate_schedule, time_to_min, min_to_time
from models import Teacher, Subject, Section, db

def run_analysis():
    print("Generating JHS schedule (diagnostic_mode=True)...")
    success, duration, best_failed_count, status, diagnostic_report = generate_schedule(phase='jhs', diagnostic_mode=True)
    
    best_details = diagnostic_report['trace']
    best_solution = diagnostic_report.get('best_solution', [])
    
    print(f"Total failures: {best_failed_count}")
    
    conflicts = [f for f in best_details if isinstance(f, dict) and f.get('reason_code') == 'TEACHER_SCHEDULE_CONFLICT']
    print(f"Total TEACHER_SCHEDULE_CONFLICT: {len(conflicts)}")
    
    # Analyze frequency per subject
    subject_freq = defaultdict(int)
    for c in conflicts:
        subject_freq[c['subject']] += 1
    
    print("\n=== Conflict Frequency per Subject ===")
    for sub, count in sorted(subject_freq.items(), key=lambda x: x[1], reverse=True):
        print(f"{sub}: {count}")
    
    # To find overlap, we need to map the teacher assignments in best_solution
    teacher_schedule = defaultdict(list)
    for p in best_solution:
        if p.get('teacher_id'):
            teacher_schedule[(p['teacher_id'], p['day'])].append({
                'start': time_to_min(p['start']),
                'end': time_to_min(p['end']),
                'section_id': p['section_id'],
                'subject_id': p['subject_id']
            })
            
    # Load metadata
    teachers = {t.id: t for t in Teacher.query.all()}
    subjects = {s.id: s for s in Subject.query.all()}
    sections = {s.id: s for s in Section.query.all()}
    
    print("\n=== Detailed Traces for Schedule Conflicts ===")
    congested_slots = defaultdict(int)
    teacher_collision_rate = defaultdict(int)
    
    for c in conflicts:
        sec_name = c['section']
        sub_name = c['subject']
        day = c['day']
        
        sec = next((s for s in sections.values() if s.name == sec_name), None)
        if not sec: continue
        
        sub = next((s for s in subjects.values() if s.name == sub_name and s.grade_level == sec.grade_level), None)
        if not sub:
            sub = next((s for s in subjects.values() if s.name == sub_name), None)
        if not sub: continue
        
        # Find eligible teachers for this subject in this section
        eligible_t_ids = []
        for t in teachers.values():
            if sub.name.upper() in [s.strip().upper() for s in str(t.subjects).split(',') if s.strip()]:
                if str(sec.grade_level) in str(t.grade_levels).split(',') or t.department == 'Both':
                    eligible_t_ids.append(t.id)
                    
        print(f"\nConflict: {sub_name} for Section {sec_name} on {day}")
        print(f"Eligible Teachers: {[teachers[t_id].name for t_id in eligible_t_ids]}")
        
        for t_id in eligible_t_ids:
            day_sched = teacher_schedule.get((t_id, day), [])
            day_sched_sorted = sorted(day_sched, key=lambda x: x['start'])
            if day_sched_sorted:
                print(f"  Teacher {teachers[t_id].name} is busy on {day}:")
                for slot in day_sched_sorted:
                    conflicting_sec = sections[slot['section_id']].name
                    conflicting_sub = subjects[slot['subject_id']].name
                    s_str = min_to_time(slot['start'])
                    e_str = min_to_time(slot['end'])
                    print(f"    {s_str} - {e_str}: {conflicting_sub} ({conflicting_sec})")
                    
                    congested_slots[f"{day} {s_str}-{e_str}"] += 1
                    teacher_collision_rate[teachers[t_id].name] += 1
            else:
                print(f"  Teacher {teachers[t_id].name} has NO assigned classes on {day}. (Why was there a conflict?)")

    print("\n=== Top 10 Most Congested Time Slots ===")
    for slot, count in sorted(congested_slots.items(), key=lambda x: x[1], reverse=True)[:10]:
        print(f"{slot}: {count} collisions")
        
    print("\n=== Top 5 Teachers with Highest Collision Rates ===")
    for t_name, count in sorted(teacher_collision_rate.items(), key=lambda x: x[1], reverse=True)[:5]:
        print(f"{t_name}: {count} collisions")

if __name__ == "__main__":
    app.app.app_context().push()
    run_analysis()
