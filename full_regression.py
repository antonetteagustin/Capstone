import sys
import json
import uuid
sys.path.append('.')
from app import app, db
from models import Section, Teacher, Classroom, Subject, Track, Schedule

def run_tests():
    passed = 0
    failed = 0
    def assert_true(cond, msg):
        nonlocal passed, failed
        if cond:
            print(f"[PASS] {msg}")
            passed += 1
        else:
            print(f"[FAIL] {msg}")
            failed += 1

    with app.test_client() as client:
        with app.app_context():
            # Login
            with client.session_transaction() as sess:
                sess['_user_id'] = '1'

            print("--- Add Operations ---")
            
            # Teacher
            t_name = f"Teacher Add {uuid.uuid4()}"
            res = client.post('/admin/teachers', data={'name': t_name, 'department': 'JHS', 'max_hours_per_day': 8, 'stay_window_hours': 9, 'preferred_days': 'Mon-Fri', 'subjects': 'Math', 'grade_levels': '7'}, headers={'X-Requested-With': 'XMLHttpRequest'})
            assert_true(res.status_code == 200, "Add Teacher Endpoint HTTP 200")
            t = Teacher.query.filter_by(name=t_name).first()
            assert_true(t is not None, "Teacher inserted")
            assert_true(t.data_status == 'Complete', "Teacher correctly marked Complete")
            
            # Classroom
            c_name = f"Room Add {uuid.uuid4()}"
            res = client.post('/admin/classrooms', data={'name': c_name, 'room_type': 'Room', 'building': 'JHS'}, headers={'X-Requested-With': 'XMLHttpRequest'})
            assert_true(res.status_code == 200, "Add Classroom Endpoint HTTP 200")
            c = Classroom.query.filter_by(name=c_name).first()
            assert_true(c is not None, "Classroom inserted")
            assert_true(c.data_status == 'Complete', "Classroom correctly marked Complete")
            
            # Section
            s_name = f"Sec Add {uuid.uuid4()}"
            res = client.post('/admin/sections', data={'name': s_name, 'department': 'JHS', 'grade_level': '7', 'adviser_id': t.id, 'room_id': c.id}, headers={'X-Requested-With': 'XMLHttpRequest'})
            print("SECTION ADD RES:", res.data)
            assert_true(res.status_code == 200, "Add Section Endpoint HTTP 200")
            s = Section.query.order_by(Section.id.desc()).first()
            assert_true(s is not None, "Section inserted")
            assert_true(s.data_status == 'Complete', "Section correctly marked Complete")
            
            # Subject
            sub_name = f"Sub Add {uuid.uuid4()}"
            res = client.post('/admin/subjects', data={'name': sub_name, 'department': 'JHS', 'duration_mins': 60, 'grade_level': '7', 'meetings_per_week': 4}, headers={'X-Requested-With': 'XMLHttpRequest'})
            assert_true(res.status_code == 200, "Add Subject Endpoint HTTP 200")
            sub = Subject.query.filter_by(name=sub_name).first()
            assert_true(sub is not None, "Subject inserted")
            assert_true(sub.data_status == 'Complete', "Subject correctly marked Complete")
            
            print("\n--- Edit Operations ---")
            # Edit Section to remove room
            res = client.post(f'/admin/sections/edit/{s.id}', data={'name': s_name, 'department': 'JHS', 'grade_level': '7', 'room_id': 'none', 'adviser_id': t.id}, headers={'X-Requested-With': 'XMLHttpRequest'})
            assert_true(res.status_code == 200, "Edit Section Endpoint HTTP 200")
            s = db.session.get(Section, s.id)
            assert_true(s.room_id is None, "Room removed from Section")
            assert_true(s.data_status == 'Incomplete', "Section properly downgraded to Incomplete on manual edit")

            print("\n--- Bulk Edit Operations ---")
            # Bulk edit teacher (change department)
            res = client.post('/admin/bulk_edit/teachers', data={'selected_ids': [t.id], 'department': 'SHS', 'confirm_overwrite': 'true'}, headers={'X-Requested-With': 'XMLHttpRequest'})
            assert_true(res.status_code in [200, 302], "Bulk Edit Teacher Endpoint completed without 500")
            t = db.session.get(Teacher, t.id)
            assert_true(t.department == 'SHS', "Bulk Edit applied department change")
            
            # Bulk Edit Subject (to check UI JSON)
            res = client.post('/admin/bulk_edit/subjects', data={'selected_ids': [sub.id], 'department': 'SHS', 'dirty_fields': '["department"]', 'confirm_overwrite': 'true'}, headers={'X-Requested-With': 'XMLHttpRequest'})
            assert_true(res.status_code == 200, "Bulk Edit Subject Endpoint completed without 500")
            json_res = res.get_json()
            assert_true(json_res is not None and json_res.get('success'), "Bulk Edit Subject returns JSON success")
            assert_true(len(json_res.get('updates', [])) > 0, "Bulk Edit Subject returns updates array")
            html = json_res['updates'][0]['row_html']
            assert_true("badge-complete" in html or "badge-incomplete" in html, "Bulk Edit Subject UI HTML contains badge")
            if "badge-complete" in html:
                print("UI BADGE VERIFIED: badge-complete")
            elif "badge-incomplete" in html:
                print("UI BADGE VERIFIED: badge-incomplete")

            print("\n--- Diagnostic PRECHECK ---")
            # Run precheck
            res = client.get('/admin/schedule/diagnostics', headers={'X-Requested-With': 'XMLHttpRequest'})
            if res.status_code != 200:
                print("PRECHECK CRASH:", res.data)
            assert_true(res.status_code == 200, "Precheck ran without crash")
            
            print("\n--- Delete Operations ---")
            # Delete Classroom
            res = client.get(f'/admin/classrooms/delete/{c.id}')
            assert_true(res.status_code in [200, 302], "Delete Classroom completed without 500")
            s = db.session.get(Section, s.id)
            assert_true(s.room_id is None, "Deleted Classroom cleared Room ID from Section")
            assert_true(s.data_status == 'Incomplete', "Deleted Classroom downgraded Section status")
            
            # Delete Teacher
            res = client.get(f'/admin/teachers/delete/{t.id}')
            assert_true(res.status_code in [200, 302], "Delete Teacher completed without 500")

            print("\n--- Import Operations ---")
            import io
            csv_data = "name,department,duration_mins,meetings_per_week,grade_level,requires_lab\nImport Sub,JHS,60,4,7,no\n"
            data = {
                'file': (io.BytesIO(csv_data.encode('utf-8')), 'test.csv')
            }
            res = client.post('/admin/subjects/import', data=data, content_type='multipart/form-data')
            assert_true(res.status_code in [200, 302], "Import Subject Endpoint HTTP OK")
            sub_imp = Subject.query.filter_by(name="Import Sub").first()
            assert_true(sub_imp is not None, "Imported Subject inserted")
            assert_true(sub_imp.data_status == 'Complete', "Imported Subject correctly evaluated completeness")

            print(f"\nCompleted: {passed} PASS | {failed} FAIL")

if __name__ == "__main__":
    run_tests()
