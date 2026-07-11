import sys
import uuid
import json
sys.path.append('.')
from app import app, db
from models import Section, Teacher, Classroom, Subject, Track, Setting

def verify_lifecycle():
    with app.test_client() as client:
        with app.app_context():
            # Create dependencies
            room1 = Classroom(name=f"Room 1 {uuid.uuid4()}", room_type="Room", building="JHS", data_status='Complete')
            room2 = Classroom(name=f"Room 2 {uuid.uuid4()}", room_type="Room", building="JHS", data_status='Complete')
            adviser1 = Teacher(name=f"Teacher 1 {uuid.uuid4()}", data_status='Complete')
            adviser2 = Teacher(name=f"Teacher 2 {uuid.uuid4()}", data_status='Complete')
            track1 = Track(name=f"Track 1 {uuid.uuid4()}", data_status='Complete')
            track2 = Track(name=f"Track 2 {uuid.uuid4()}", data_status='Complete')
            db.session.add_all([room1, room2, adviser1, adviser2, track1, track2])
            db.session.commit()
            
            # Setup Section perfectly
            sec = Section(name=f"Lifecycle Section {uuid.uuid4()}", department="SHS", grade_level="11", room_id=room1.id, adviser_id=adviser1.id, track_id=track1.id, data_status='Complete')
            db.session.add(sec)
            db.session.commit()
            
            sec_id = sec.id
            sec_name = sec.name
            sec_dept = sec.department
            sec_grade = sec.grade_level
            room1_id, room2_id = room1.id, room2.id
            adv1_id, adv2_id = adviser1.id, adviser2.id
            trk1_id, trk2_id = track1.id, track2.id
            
        with client.session_transaction() as sess:
            sess['_user_id'] = '1' # Admin
            
        print("\n--- SCENARIO: Section -> Room ---")
        with app.app_context():
            sec = db.session.get(Section, sec_id)
            print(f"1. Initial status: {sec.data_status}")
            
        # Delete Room 1
        client.get(f'/admin/classrooms/delete/{room1_id}')
        
        with app.app_context():
            sec = db.session.get(Section, sec_id)
            print(f"2. Status after deleting dependency (Room 1): {sec.data_status}")
            
            # Manually force to Incomplete to test if Edit fixes it
            sec.data_status = 'Incomplete'
            db.session.commit()
            print(f"   (Force-setting status to Incomplete to test Reassignment)")
            
        # Assign Room 2 via Edit
        payload = {
            'name': sec_name, 'department': sec_dept, 'grade_level': sec_grade,
            'room_id': room2_id, 'adviser_id': adv1_id, 'track_id': trk1_id
        }
        res = client.post(f'/admin/sections/edit/{sec_id}', data=payload, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        with app.app_context():
            sec = db.session.get(Section, sec_id)
            print(f"3. Status after assigning new Room via Edit: {sec.data_status}")
            
            try:
                json_data = json.loads(res.data)
                row_html = json_data.get('row_html', '')
                ui_status = "Complete" if "badge-complete" in row_html else "Incomplete"
                print(f"4. Frontend UI status in AJAX response: {ui_status}")
            except Exception as e:
                print(f"Error parsing AJAX: {e}")

        print("\n--- SCENARIO: Subject -> Lab Room ---")
        with app.app_context():
            lab1 = Classroom(name=f"Lab 1 {uuid.uuid4()}", room_type="Laboratory", building="JHS")
            lab2 = Classroom(name=f"Lab 2 {uuid.uuid4()}", room_type="Laboratory", building="JHS")
            db.session.add_all([lab1, lab2])
            db.session.commit()
            
            subj = Subject(name=f"Subj {uuid.uuid4()}", department="JHS", requires_lab=True, lab_room_id=lab1.id, data_status='Complete', duration_mins=60, grade_level='7', meetings_per_week=4)
            db.session.add(subj)
            db.session.commit()
            
            subj_id = subj.id
            subj_name = subj.name
            subj_dept = subj.department
            subj_dur = subj.duration_mins
            subj_gl = subj.grade_level
            subj_mpw = subj.meetings_per_week
            lab1_id, lab2_id = lab1.id, lab2.id
            print(f"1. Initial status: {subj.data_status}")
            
        client.get(f'/admin/classrooms/delete/{lab1_id}')
        
        with app.app_context():
            subj = db.session.get(Subject, subj_id)
            print(f"2. Status after deleting dependency (Lab 1): {subj.data_status}")
            subj.data_status = 'Incomplete'
            db.session.commit()
            print(f"   (Force-setting status to Incomplete to test Reassignment)")
            
        payload = {
            'name': subj_name, 'department': subj_dept, 'requires_lab': 'yes', 'lab_room_id': lab2_id,
            'duration_mins': subj_dur, 'grade_level': subj_gl, 'meetings_per_week': subj_mpw
        }
        res = client.post(f'/admin/subjects/edit/{subj_id}', data=payload, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        with app.app_context():
            subj = db.session.get(Subject, subj_id)
            print(f"3. Status after assigning new Lab Room via Edit: {subj.data_status}")
            try:
                json_data = json.loads(res.data)
                row_html = json_data.get('row_html', '')
                ui_status = "Complete" if "badge-complete" in row_html else "Incomplete"
                print(f"4. Frontend UI status in AJAX response: {ui_status}")
            except:
                pass

if __name__ == "__main__":
    verify_lifecycle()
