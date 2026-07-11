from app import app
from models import ScheduleRun, Schedule, Teacher, Section, Subject
import json
from collections import defaultdict

def t2m(ts):
    h, m = map(int, ts.split(":"))
    return h * 60 + m

def m2t(m):
    return f"{m // 60:02d}:{m % 60:02d}"

with app.app_context():
    run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
    j35 = Section.query.filter(Section.name.ilike("%J35%")).first()
    if not j35:
        print("Section J35 not found. Available sections:")
        for s in Section.query.filter(Section.department == "JHS").all():
            print(f"  {s.name}")
        exit(1)

    print(f"=== Section: {j35.name} (ID={j35.id}, Grade={j35.grade_level}, Dept={j35.department}) ===\n")

    # All placed slots for J35
    j35_slots = (Schedule.query
                 .filter_by(run_id=run.id, section_id=j35.id)
                 .order_by(Schedule.day_of_week, Schedule.start_time)
                 .all())

    print(f"Placed slots for J35: {len(j35_slots)}")
    for s in j35_slots:
        t = Teacher.query.get(s.teacher_id)
        sub = Subject.query.get(s.subject_id)
        print(f"  {s.day_of_week:<12} {s.start_time}-{s.end_time}  {sub.name:<30} -> {t.name}")

    print()

    # Identify AP and Filipino teachers for J35
    conflict_subs = {
        "AP":      {"day": "Tuesday"},
        "Filipino": {"day": "Friday"},
    }

    for sub_name, info in conflict_subs.items():
        target_day = info["day"]
        print(f"{'='*60}")
        print(f"INVESTIGATING: {sub_name} on {target_day} for J35")
        print(f"{'='*60}")

        sub_obj = Subject.query.filter(
            Subject.name.ilike(f"%{sub_name}%"),
            Subject.department == "JHS"
        ).first()
        if not sub_obj:
            print(f"  Subject '{sub_name}' not found in DB.\n")
            continue

        # All teachers eligible for this subject at Grade 10
        all_teachers = Teacher.query.all()
        eligible = []
        for t in all_teachers:
            if not t.subjects:
                continue
            sub_list = [x.strip().upper() for x in t.subjects.split(",")]
            if sub_name.upper() in sub_list or any(sub_name.upper() in x for x in sub_list):
                eligible.append(t)

        print(f"  Eligible teacher pool ({len(eligible)} teachers):")

        # For each eligible teacher, show their full schedule on target_day
        for t in eligible:
            day_slots = (Schedule.query
                         .filter_by(run_id=run.id, teacher_id=t.id, day_of_week=target_day)
                         .order_by(Schedule.start_time)
                         .all())

            total_mins = sum(t2m(s.end_time) - t2m(s.start_time) for s in day_slots)
            max_cap = t.max_hours_per_day
            utilization = f"{total_mins}/{max_cap}m ({total_mins/max_cap*100:.0f}%)"

            # Find gaps (free windows) on this day — assume shift 07:00-17:00 as rough bound
            SHIFT_START, SHIFT_END = 7*60, 17*60
            busy_ranges = sorted([(t2m(s.start_time), t2m(s.end_time)) for s in day_slots])
            free_windows = []
            cursor = SHIFT_START
            for (bs, be) in busy_ranges:
                if cursor < bs:
                    free_windows.append((cursor, bs))
                cursor = max(cursor, be)
            if cursor < SHIFT_END:
                free_windows.append((cursor, SHIFT_END))

            free_str = ", ".join(f"{m2t(a)}-{m2t(b)} ({b-a}m)" for a, b in free_windows if b-a >= sub_obj.duration_mins)
            status = "AVAILABLE" if free_str else "FULLY BLOCKED"

            print(f"\n  [{t.id:3}] {t.name:<28} load={utilization:<20} status={status}")
            if day_slots:
                for s in day_slots:
                    sec = Section.query.get(s.section_id)
                    sub2 = Subject.query.get(s.subject_id)
                    print(f"         {s.start_time}-{s.end_time}  {sub2.name:<25} -> {sec.name}")
            else:
                print(f"         (no slots on {target_day})")
            if free_str:
                print(f"         Free windows >= {sub_obj.duration_mins}m: {free_str}")

        print()
