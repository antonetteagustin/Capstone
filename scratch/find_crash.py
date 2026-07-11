from app import app, db
from models import Subject, Section, Teacher, Classroom
from scheduler import generate_schedule
import traceback

with app.app_context():
    try:
        success, duration, conflicts, reason, diag_report = generate_schedule(phase='all', commit=False, mode='PRECHECK')
        print("Initial run SUCCESS. Now breaking data...")
    except Exception as e:
        print("Initial run FAILED:", type(e).__name__, str(e))
        traceback.print_exc()

    # Try breaking different things to see what causes 'NoneType' object has no attribute 'id'
    
    # 1. Subject with missing lab_room
    try:
        print("\n--- Test 1: Subject with lab_room_id missing in DB ---")
        s = Subject.query.filter_by(requires_lab=True).first()
        if s:
            old_val = s.lab_room_id
            s.lab_room_id = 999999 # Non-existent room
            db.session.flush()
            generate_schedule(phase='all', commit=False, mode='PRECHECK')
            s.lab_room_id = old_val
            db.session.flush()
            print("Test 1 SUCCESS")
    except Exception as e:
        print("Test 1 FAILED:", type(e).__name__, str(e))
        traceback.print_exc()
        db.session.rollback()

    # 2. Section with missing adviser
    try:
        print("\n--- Test 2: Section with adviser_id missing in DB ---")
        sec = Section.query.filter(Section.adviser_id.isnot(None)).first()
        if sec:
            old_val = sec.adviser_id
            sec.adviser_id = 999999 # Non-existent teacher
            db.session.flush()
            generate_schedule(phase='all', commit=False, mode='PRECHECK')
            sec.adviser_id = old_val
            db.session.flush()
            print("Test 2 SUCCESS")
    except Exception as e:
        print("Test 2 FAILED:", type(e).__name__, str(e))
        traceback.print_exc()
        db.session.rollback()

    # 3. Section with missing room
    try:
        print("\n--- Test 3: Section with room_id missing in DB ---")
        sec = Section.query.filter(Section.room_id.isnot(None)).first()
        if sec:
            old_val = sec.room_id
            sec.room_id = 999999 # Non-existent room
            db.session.flush()
            generate_schedule(phase='all', commit=False, mode='PRECHECK')
            sec.room_id = old_val
            db.session.flush()
            print("Test 3 SUCCESS")
    except Exception as e:
        print("Test 3 FAILED:", type(e).__name__, str(e))
        traceback.print_exc()
        db.session.rollback()

