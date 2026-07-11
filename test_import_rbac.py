import os
import json
import logging
import traceback
from app import app, db
from models import User, Teacher, Subject, Section, Classroom

def create_test_users():
    users = {
        'admin_jhs_test': 'admin_jhs',
        'admin_shs_test': 'admin_shs',
        'admin_test': 'admin'
    }
    with app.app_context():
        for username, role in users.items():
            user = User.query.filter_by(username=username).first()
            if not user:
                user = User(username=username)
                db.session.add(user)
            user.role = role
            user.is_super_admin = (role == 'admin')
            user.password = 'pbkdf2:sha256:600000$mock$mock'
        db.session.commit()

def run_tests():
    create_test_users()
    client = app.test_client()

    modules = ['teachers', 'classrooms', 'sections', 'subjects']
    roles = [
        ('admin_jhs_test', 'JHS', ['JHS', 'Both'], ['SHS']),
        ('admin_shs_test', 'SHS', ['SHS', 'Both'], ['JHS']),
        ('admin_test', 'admin', ['JHS', 'SHS', 'Both'], [])
    ]

    results = []

    def log_result(test_name, status, details=""):
        results.append(f"[{status}] {test_name}: {details}")

    with app.app_context():
        for username, role_name, allowed_depts, rejected_depts in roles:
            client = app.test_client()
            user = User.query.filter_by(username=username).first()
            
            with client.session_transaction() as sess:
                sess.clear()
                sess['_user_id'] = str(user.id)
                sess['_fresh'] = True

            for module in modules:
                # 1. Test Preview endpoint
                # We will send text_data as if it was extracted
                if module == 'teachers':
                    text_data = "Name|Department\nTeacher JHS|JHS\nTeacher SHS|SHS\nTeacher Both|Both"
                elif module == 'classrooms':
                    text_data = "Name|Building|Type\nRoom JHS|JHS|Room\nRoom SHS|SHS|Room\nRoom Both|Both|Room"
                elif module == 'sections':
                    text_data = "Name|Department|Grade Level|Track|Adviser|Room|Is Section A\nSec JHS|JHS|7||||No\nSec SHS|SHS|11||||No\nSec Both|Both|8||||No"
                elif module == 'subjects':
                    text_data = "Name|Department|Duration|Requires Lab\nSubj JHS|JHS|60|No\nSubj SHS|SHS|60|No\nSubj Both|Both|60|No"
                
                resp = client.post(f'/admin/import/{module}/preview', data={'text_data': text_data})
                
                try:
                    data = resp.get_json()['data']
                    for row in data:
                        dept = row.get('building') if module == 'classrooms' else row.get('department')
                        
                        is_allowed = dept in allowed_depts
                        
                        has_unauthorized_error = any('Unauthorized' in err for err in row.get('_errors', []))
                        
                        if is_allowed:
                            if has_unauthorized_error:
                                log_result(f"{role_name} - {module} - {dept} (Preview)", "FAIL", "Should be allowed but got unauthorized error.")
                            else:
                                log_result(f"{role_name} - {module} - {dept} (Preview)", "PASS")
                        else:
                            if has_unauthorized_error and not row.get('_is_complete', True):
                                log_result(f"{role_name} - {module} - {dept} (Preview)", "PASS")
                            else:
                                log_result(f"{role_name} - {module} - {dept} (Preview)", "FAIL", f"Should be rejected. Errors: {row.get('_errors')}, Is_complete: {row.get('_is_complete')}")
                except Exception as e:
                    log_result(f"{role_name} - {module} (Preview)", "FAIL", f"Exception: {str(e)}")

                # 2. Test Confirm endpoint (Defensive check with tampered payload)
                for rejected_dept in rejected_depts:
                    # Construct a tampered payload that looks valid but has unauthorized dept
                    tampered_row = {
                        'name': f'Tampered {module} {rejected_dept}',
                        '_status': 'new',
                        '_is_complete': True,
                        '_errors': []
                    }
                    if module == 'teachers':
                        tampered_row['department'] = rejected_dept
                        tampered_row['max_hours_per_day'] = 6
                    elif module == 'classrooms':
                        tampered_row['building'] = rejected_dept
                        tampered_row['room_type'] = 'Room'
                    elif module == 'sections':
                        tampered_row['department'] = rejected_dept
                        tampered_row['grade_level'] = 10 if rejected_dept == 'JHS' else 11
                    elif module == 'subjects':
                        tampered_row['department'] = rejected_dept
                        tampered_row['duration_mins'] = 60
                        tampered_row['requires_lab'] = False
                        
                    resp_confirm = client.post(f'/admin/import/{module}/confirm', json={'data': [tampered_row]})
                    
                    try:
                        confirm_data = resp_confirm.get_json()
                        skipped = confirm_data.get('skipped', 0)
                        errors = confirm_data.get('errors', [])
                        has_unauthorized_error = any('Unauthorized' in err for err in errors)
                        
                        if skipped == 1 and has_unauthorized_error:
                            log_result(f"{role_name} - {module} - {rejected_dept} (Confirm Tampered)", "PASS")
                        else:
                            log_result(f"{role_name} - {module} - {rejected_dept} (Confirm Tampered)", "FAIL", f"Skipped: {skipped}, Errors: {errors}")
                            
                        # Verify DB
                        if module == 'teachers':
                            count = Teacher.query.filter_by(name=tampered_row['name']).count()
                        elif module == 'classrooms':
                            count = Classroom.query.filter_by(name=tampered_row['name']).count()
                        elif module == 'sections':
                            count = Section.query.filter_by(name=tampered_row['name']).count()
                        elif module == 'subjects':
                            count = Subject.query.filter_by(name=tampered_row['name']).count()
                            
                        if count == 0:
                            log_result(f"{role_name} - {module} - {rejected_dept} (DB Check)", "PASS")
                        else:
                            log_result(f"{role_name} - {module} - {rejected_dept} (DB Check)", "FAIL", "Record was persisted to DB despite tampered payload!")
                    except Exception as e:
                        log_result(f"{role_name} - {module} - {rejected_dept} (Confirm Tampered)", "FAIL", f"Exception: {str(e)}")

    for res in results:
        print(res)

if __name__ == '__main__':
    run_tests()
