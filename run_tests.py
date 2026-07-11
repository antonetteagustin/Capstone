import os
import json
import io
from app import app, db, User, Teacher, Classroom, Section, Subject

def get_db_state(module):
    if module == 'teachers': return {t.name: t.department for t in Teacher.query.all()}
    if module == 'classrooms': return {c.name: c.room_type for c in Classroom.query.all()}
    if module == 'sections': return {s.name: s.department for s in Section.query.all()}
    if module == 'subjects': return {s.name: s.department for s in Subject.query.all()}

def clear_db():
    Section.query.delete()
    Teacher.query.delete()
    Classroom.query.delete()
    Subject.query.delete()
    db.session.commit()

def run_tests():
    with app.app_context():
        # Ensure admin password is known
        admin = User.query.filter_by(username='admin').first()
        from werkzeug.security import generate_password_hash
        if not admin:
            admin = User(username='admin', password=generate_password_hash('123'), role='admin')
            db.session.add(admin)
        else:
            admin.password = generate_password_hash('123')
        db.session.commit()

    client = app.test_client()
    
    # Login via session
    with client.session_transaction() as sess:
        sess['_user_id'] = '1'
        sess['_fresh'] = True
    
    with app.app_context():
        clear_db()

    modules = [
        ('teachers', "Name\tDepartment\tMax Hours\tStay Window\tGrade Levels\tMaster?\tPreferred Days\tSubjects\nTest Teacher\tJHS\t\t\t\t\t\t"),
        ('classrooms', "Name\tRoom Type\tBuilding\nTest Room\t\t"),
        ('sections', "Name\tDepartment\tGrade Level\tTrack\tAdviser\tRoom\tSection A?\nTest Section\tJHS\t\t\t\t\t"),
        ('subjects', "Name\tDepartment\tDuration Mins\tMeetings\tLab\tGrade Level\tTrack\nTest Subject\tJHS\t\t\t\t\t")
    ]

    for module, incomplete_csv in modules:
        print(f"\n--- Testing Module: {module.upper()} ---")
        
        # 1. First import with incomplete data
        print("1. First import (incomplete)")
        res1 = client.post(f'/admin/import/{module}/preview', data={'text_data': incomplete_csv})
        data1 = json.loads(res1.data)
        print("Preview 1 statuses:", [r.get('_status') for r in data1['data']])
        
        conf1 = client.post(f'/admin/import/{module}/confirm', json={'data': data1['data']})
        print("Confirm 1:", json.loads(conf1.data))

        # 2. Second import with completed data
        print("\n2. Second import (completed data)")
        if module == 'teachers':
            complete_csv = "Name\tDepartment\tMax Hours\tStay Window\tGrade Levels\tMaster?\tPreferred Days\tSubjects\nTest Teacher\tJHS\t6\t8\t7\tNo\tMon-Fri\tMath"
        elif module == 'classrooms':
            complete_csv = "Name\tRoom Type\tBuilding\nTest Room\tRoom\tJHS"
        elif module == 'sections':
            # Needs a teacher and room to be complete
            with app.app_context():
                t = Teacher(name="Adv1", department="JHS")
                r = Classroom(name="Rm1", room_type="Room", building="JHS")
                db.session.add_all([t, r])
                db.session.commit()
            complete_csv = "Name\tDepartment\tGrade Level\tTrack\tAdviser\tRoom\tSection A?\nTest Section\tJHS\t7\tNone\tAdv1\tRm1\tNo"
        elif module == 'subjects':
            complete_csv = "Name\tDepartment\tDuration Mins\tMeetings\tLab\tGrade Level\tTrack\nTest Subject\tJHS\t60\t4\tNo\t7\tNone"
            
        res2 = client.post(f'/admin/import/{module}/preview', data={'text_data': complete_csv})
        data2 = json.loads(res2.data)
        print("Preview 2 statuses:", [r.get('_status') for r in data2['data']])
        
        conf2 = client.post(f'/admin/import/{module}/confirm', json={'data': data2['data']})
        print("Confirm 2:", json.loads(conf2.data))

        # 3. Repeated re-import of same completed file
        print("\n3. Re-importing same completed file")
        res3 = client.post(f'/admin/import/{module}/preview', data={'text_data': complete_csv})
        data3 = json.loads(res3.data)
        print("Preview 3 statuses:", [r.get('_status') for r in data3['data']])
        
        conf3 = client.post(f'/admin/import/{module}/confirm', json={'data': data3['data']})
        print("Confirm 3:", json.loads(conf3.data))

        # 4. Import with blank optional fields (to check preservation of existing valid data)
        print("\n4. Import with blank optional fields (existing data should be preserved)")
        if module == 'teachers':
            blank_csv = "Name\tDepartment\nTest Teacher\tJHS"
        elif module == 'classrooms':
            blank_csv = "Name\nTest Room"
        elif module == 'sections':
            blank_csv = "Name\tDepartment\nTest Section\tJHS"
        elif module == 'subjects':
            blank_csv = "Name\tDepartment\nTest Subject\tJHS"
            
        res4 = client.post(f'/admin/import/{module}/preview', data={'text_data': blank_csv})
        data4 = json.loads(res4.data)
        print("Preview 4 statuses:", [r.get('_status') for r in data4['data']])
        
        conf4 = client.post(f'/admin/import/{module}/confirm', json={'data': data4['data']})
        print("Confirm 4:", json.loads(conf4.data))
        
        # Verify db state
        with app.app_context():
            if module == 'teachers':
                obj = Teacher.query.filter_by(name="Test Teacher").first()
                print("Final DB state for Test Teacher:", f"max_hours={obj.max_hours_per_day}, subjects={obj.subjects}")
            elif module == 'classrooms':
                obj = Classroom.query.filter_by(name="Test Room").first()
                print("Final DB state for Test Room:", f"room_type={obj.room_type}, building={obj.building}")
            elif module == 'sections':
                obj = Section.query.filter_by(name="Test Section").first()
                print("Final DB state for Test Section:", f"grade_level={obj.grade_level}")
            elif module == 'subjects':
                obj = Subject.query.filter_by(name="Test Subject").first()
                print("Final DB state for Test Subject:", f"duration={obj.duration_mins}")

        print("-" * 50)

if __name__ == "__main__":
    run_tests()
