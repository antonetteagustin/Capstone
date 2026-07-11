import sys
from app import app, db
from models import User, Subject, Classroom

with app.test_client() as client:
    with app.app_context():
        Subject.query.filter(Subject.name.like('Test_%')).delete()
        db.session.commit()

        admin = User.query.filter_by(username='admin').first()
        if not admin:
            from werkzeug.security import generate_password_hash
            admin = User(username='admin', password=generate_password_hash('admin123'), role='admin')
            db.session.add(admin)
            db.session.commit()
            
        lab = Classroom.query.filter_by(name='Test Lab Room').first()
        if not lab:
            lab = Classroom(name='Test Lab Room', room_type='Laboratory')
            db.session.add(lab)
            db.session.commit()

        # Let's directly create Subjects in DB to test the EDIT route which is what matters
        s1 = Subject(
            name='Test_Subj_1',
            department='JHS',
            duration_mins=60,
            grade_level='7',
            requires_lab=True,
            lecture_sessions=3,
            lab_sessions=2,
            lab_room_id=lab.id,
            meetings_per_week=5
        )
        s3 = Subject(
            name='Test_Subj_TLE',
            department='JHS',
            duration_mins=120,
            grade_level='9,10',
            is_tle_specialization=True,
            meetings_per_week=2
        )
        s4 = Subject(
            name='Test_Subj_NoLab',
            department='SHS',
            duration_mins=60,
            grade_level='11',
            meetings_per_week=4,
            requires_lab=False,
            track='STEM'
        )
        db.session.add_all([s1, s3, s4])
        db.session.commit()
        
        s1_id = s1.id
        s3_id = s3.id
        s4_id = s4.id

    client.post('/login', data={'username': 'admin', 'password': 'admin123'}, follow_redirects=True)
    
    print("--- TEST 1: LAB ASSIGNMENT PERSISTENCE ---")
    with app.app_context():
        s1 = Subject.query.get(s1_id)
        print(f"BEFORE EDIT -> ID: {s1.id}, requires_lab: {s1.requires_lab}, lab_room_id: {s1.lab_room_id}")
        
        edit_data = {
            'id': str(s1.id),
            'name': s1.name,
            'department': s1.department,
            'duration_mins': str(s1.duration_mins),
            'grade_level': s1.grade_level,
            'requires_lab': 'on',
            'lecture_sessions': str(s1.lecture_sessions),
            'lab_sessions': str(s1.lab_sessions),
            'lab_room_id': str(s1.lab_room_id)
        }
        
    resp2 = client.post(f'/admin/subjects/edit/{s1_id}', data=edit_data, follow_redirects=True)
    
    with app.app_context():
        s1_after = Subject.query.get(s1_id)
        print(f"POST EDIT Status: {resp2.status_code}")
        print(f"AFTER EDIT -> lab_room_id: {s1_after.lab_room_id}")

        print("\n--- TEST 2: SESSION SPLIT PERSISTENCE ---")
        print(f"BEFORE EDIT -> lecture_sessions: {s1.lecture_sessions}, lab_sessions: {s1.lab_sessions}")
        print(f"AFTER EDIT -> lecture_sessions: {s1_after.lecture_sessions}, lab_sessions: {s1_after.lab_sessions}")
        
    print("\n--- TEST 3: TLE SPECIALIZATION SUBJECT ---")
    with app.app_context():
        s3 = Subject.query.get(s3_id)
        print(f"BEFORE EDIT -> ID: {s3.id}, is_tle_specialization: {s3.is_tle_specialization}")
        
        edit_data_3 = {
            'id': str(s3.id),
            'name': s3.name,
            'department': s3.department,
            'duration_mins': str(s3.duration_mins),
            'grade_level': s3.grade_level,
            'is_tle_specialization': 'on',
            'meetings_per_week': str(s3.meetings_per_week)
        }
        
    resp4 = client.post(f'/admin/subjects/edit/{s3_id}', data=edit_data_3, follow_redirects=True)
    
    with app.app_context():
        s3_after = Subject.query.get(s3_id)
        print(f"POST EDIT Status: {resp4.status_code}")
        print(f"AFTER EDIT -> is_tle_specialization: {s3_after.is_tle_specialization}")

    print("\n--- TEST 4: NON-LAB SUBJECT ---")
    with app.app_context():
        s4 = Subject.query.get(s4_id)
        print(f"BEFORE EDIT -> ID: {s4.id}, requires_lab: {s4.requires_lab}, meetings: {s4.meetings_per_week}")

