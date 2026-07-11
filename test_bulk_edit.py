import sys
import json
import uuid
from werkzeug.datastructures import MultiDict
from app import app, db
from models import User, Classroom, Subject, Teacher, Section

def run_tests():
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    
    with app.test_client() as client:
        with app.app_context():
            # Ensure admin exists
            admin = User.query.filter_by(role='admin').first()
            if not admin:
                admin = User(username='test_admin', role='admin')
                admin.set_password('password')
                db.session.add(admin)
                db.session.commit()
            
            # Login
            with client.session_transaction() as sess:
                sess['_user_id'] = str(admin.id)
                sess['_fresh'] = True
            
            sfx = uuid.uuid4().hex[:6]
            
            # Create unique fixtures
            c1 = Classroom(name=f'TestRoom1_{sfx}', room_type='Lecture', building='Building A')
            c2 = Classroom(name=f'TestRoom2_{sfx}', room_type='Lecture', building='Building A')
            
            s1 = Subject(name=f'TestSub1_{sfx}', department='JHS', duration_mins=60)
            s2 = Subject(name=f'TestSub2_{sfx}', department='JHS', duration_mins=60)
            
            t1 = Teacher(name=f'TestTeacher1_{sfx}', department='JHS', max_hours_per_day=4)
            t2 = Teacher(name=f'TestTeacher2_{sfx}', department='JHS', max_hours_per_day=4)
            t3 = Teacher(name=f'TestTeacher3_{sfx}', department='JHS', max_hours_per_day=4)
            
            sec1 = Section(name=f'TestSec1_{sfx}', grade_level='7', department='JHS')
            sec2 = Section(name=f'TestSec2_{sfx}', grade_level='7', department='JHS')
            sec3 = Section(name=f'TestSec3_{sfx}', grade_level='7', department='JHS')
            
            try:
                db.session.add_all([c1, c2, s1, s2, t1, t2, t3, sec1, sec2, sec3])
                db.session.commit()
                
                print("--- Classroom Management ---")
                form_c = MultiDict([('selected_ids', str(c1.id)), ('selected_ids', str(c2.id)), ('building', 'Building B')])
                res_c = client.post('/admin/bulk_edit/classrooms', data=form_c, headers={'X-Requested-With': 'XMLHttpRequest'})
                print(f"Classrooms HTTP: {res_c.status_code}")
                db.session.refresh(c1)
                db.session.refresh(c2)
                print(f"Classroom 1 Building: {c1.building}")
                print(f"Classroom 2 Building: {c2.building}")
                
                print("--- Subject Management ---")
                form_s = MultiDict([('selected_ids', str(s1.id)), ('selected_ids', str(s2.id)), ('dirty_fields', json.dumps(['duration_mins'])), ('duration_mins', '90')])
                res_s = client.post('/admin/bulk_edit/subjects', data=form_s, headers={'X-Requested-With': 'XMLHttpRequest'})
                print(f"Subjects HTTP: {res_s.status_code}")
                db.session.refresh(s1)
                db.session.refresh(s2)
                print(f"Subject 1 Duration: {s1.duration_mins}")
                print(f"Subject 2 Duration: {s2.duration_mins}")
                
                print("--- Teacher Management ---")
                form_t = MultiDict([('selected_ids', str(t1.id)), ('selected_ids', str(t2.id)), ('selected_ids', str(t3.id)), ('max_hours_per_day', '6')])
                res_t = client.post('/admin/bulk_edit/teachers', data=form_t, headers={'X-Requested-With': 'XMLHttpRequest'})
                print(f"Teachers HTTP: {res_t.status_code}")
                db.session.refresh(t1)
                db.session.refresh(t2)
                db.session.refresh(t3)
                print(f"Teacher 1 Max Hours: {t1.max_hours_per_day}")
                print(f"Teacher 2 Max Hours: {t2.max_hours_per_day}")
                print(f"Teacher 3 Max Hours: {t3.max_hours_per_day}")
                
                print("--- Section Management ---")
                # Regression: request.form.getlist('selected_ids') receives separate values
                form_sec = MultiDict([('selected_ids', str(sec1.id)), ('selected_ids', str(sec2.id)), ('selected_ids', str(sec3.id)), ('grade_level', '8')])
                res_sec = client.post('/admin/bulk_edit/sections', data=form_sec, headers={'X-Requested-With': 'XMLHttpRequest'})
                print(f"Sections HTTP (3 records): {res_sec.status_code}")
                db.session.refresh(sec1)
                db.session.refresh(sec2)
                db.session.refresh(sec3)
                print(f"Section 1 Grade: {sec1.grade_level}")
                print(f"Section 2 Grade: {sec2.grade_level}")
                print(f"Section 3 Grade: {sec3.grade_level}")
                
                # Regression: consecutive bulk edits do not accumulate hidden inputs
                form_sec2 = MultiDict([('selected_ids', str(sec1.id)), ('selected_ids', str(sec2.id)), ('grade_level', '9')])
                res_sec2 = client.post('/admin/bulk_edit/sections', data=form_sec2, headers={'X-Requested-With': 'XMLHttpRequest'})
                print(f"Sections HTTP (2 records): {res_sec2.status_code}")
                db.session.refresh(sec1)
                db.session.refresh(sec2)
                db.session.refresh(sec3)
                print(f"Section 1 Grade after consecutive edit: {sec1.grade_level}")
                print(f"Section 2 Grade after consecutive edit: {sec2.grade_level}")
                print(f"Section 3 Grade after consecutive edit (should be untouched): {sec3.grade_level}")
                
                print("--- Validation Testing ---")
                s1.data_version = 5
                db.session.commit()
                form_val = MultiDict([('selected_ids', str(s1.id)), ('dirty_fields', json.dumps(['duration_mins'])), ('duration_mins', '120'), (f'versions_{s1.id}', '4')])
                res_val = client.post('/admin/bulk_edit/subjects', data=form_val, headers={'X-Requested-With': 'XMLHttpRequest'})
                print(f"Validation HTTP (Conflict): {res_val.status_code}")
                try:
                    print(f"Validation Msg: {res_val.json['msg']}")
                except:
                    pass
                db.session.refresh(s1)
                print(f"Subject 1 Duration after conflict: {s1.duration_mins}")

            finally:
                # Cleanup guaranteed
                for obj in [c1, c2, s1, s2, t1, t2, t3, sec1, sec2, sec3]:
                    if db.session.object_session(obj):
                        db.session.delete(obj)
                    else:
                        refreshed = db.session.merge(obj)
                        db.session.delete(refreshed)
                db.session.commit()
                print("\nCleanup completed.")

if __name__ == '__main__':
    run_tests()
