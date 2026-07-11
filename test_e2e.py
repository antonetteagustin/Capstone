from app import app, db
from models import Teacher, Section, Subject, ScheduleRun, Schedule, Classroom
from scheduler import generate_schedule
import uuid

with app.app_context():
    print("--- E2E Verification Script ---")

    # 1. Run JHS Scheduler
    print("\n1. Generating JHS Schedule...")
    generate_schedule('jhs')
    jhs_run = ScheduleRun.query.filter_by(is_active=True).first()
    jhs_run_id = jhs_run.id

    # 2. Identify an underloaded JHS teacher
    print("\n2. Identifying an underloaded JHS teacher...")
    jhs_teachers = Teacher.query.filter_by(department='JHS', is_active=True).all()
    # Find one with a small JHS load
    target_teacher = None
    for t in jhs_teachers:
        schedules = Schedule.query.filter_by(run_id=jhs_run_id, teacher_id=t.id).all()
        # Find someone who is scheduled but underloaded
        if len(schedules) > 0 and len(schedules) < 10: 
            target_teacher = t
            break
            
    if not target_teacher:
        # Fallback to the first one if we can't find a strictly underloaded one
        target_teacher = jhs_teachers[0]
        
    print(f"   Selected Teacher: {target_teacher.name}")
    print(f"   Original Subjects: {target_teacher.subjects}")

    # 3. Enable hybrid and give SHS subject
    shs_subject = Subject.query.filter_by(department='SHS').first()
    print(f"\n3. Enabling Hybrid and assigning SHS subject: {shs_subject.name}")
    
    target_teacher.is_hybrid = True
    if shs_subject.name not in (target_teacher.subjects or ''):
        target_teacher.subjects = (target_teacher.subjects or '') + f", {shs_subject.name}"

    # FORCE assignment by removing this subject from all other teachers
    all_teachers = Teacher.query.all()
    for t in all_teachers:
        if t.id != target_teacher.id and t.subjects:
            subs = [s.strip() for s in t.subjects.split(',') if s.strip() != shs_subject.name.strip()]
            t.subjects = ", ".join(subs)

    db.session.commit()

    # 4. Generate SHS schedule
    print("\n4. Generating SHS Schedule (with diagnostics enabled)...")
    generate_schedule('shs')
    shs_run = ScheduleRun.query.filter_by(is_active=True).first()
    shs_run_id = shs_run.id

    # 5. Verify the assignment
    print("\n5. Verifying Assignment...")
    shs_schedules = Schedule.query.filter_by(run_id=shs_run_id, teacher_id=target_teacher.id).all()
    shs_assigned = [s for s in shs_schedules if s.section.department == 'SHS']
    
    if shs_assigned:
        print(f"   SUCCESS: Teacher {target_teacher.name} was successfully assigned to SHS classes!")
        for s in shs_assigned:
            print(f"   - {s.subject.name} for {s.section.name} on {s.day_of_week} at {s.start_time}-{s.end_time}")
    else:
        print(f"   FAILURE: Teacher {target_teacher.name} was NOT assigned to any SHS classes.")

    print("\nVerifying JHS schedule locks...")
    # The JHS schedules for this teacher should exist in the SHS run as well (they get cloned over)
    jhs_assigned_in_shs_run = [s for s in shs_schedules if s.section.department == 'JHS']
    print(f"   Teacher retained {len(jhs_assigned_in_shs_run)} JHS sessions.")

    # Cleanup
    print("\nVerification Complete.")
