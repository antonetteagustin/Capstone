import os
from flask import Flask, request, jsonify
from app import app, db, admin_import_preview, admin_import_confirm
from models import User, Teacher, Subject, Section, Classroom
from flask_login import current_user
from unittest.mock import patch

def test_logic():
    modules = ['teachers', 'classrooms', 'sections', 'subjects']
    roles = [
        ('admin_jhs_test', 'admin_jhs', 'JHS', ['JHS', 'Both'], ['SHS']),
        ('admin_shs_test', 'admin_shs', 'SHS', ['SHS', 'Both'], ['JHS']),
        ('admin_test', 'admin', 'ALL', ['JHS', 'SHS', 'Both'], [])
    ]

    with app.app_context():
        for username, role, user_dept, allowed_depts, rejected_depts in roles:
            # Mock the user directly in the functions
            class MockUser:
                def __init__(self, r):
                    self.role = r
                    self.is_authenticated = True
                    self.is_super_admin = (r == 'admin')
                    self.username = "mock"
                    
            mock_user = MockUser(role)

            for module in modules:
                with app.test_request_context(f'/admin/import/{module}/preview', method='POST'):
                    if module == 'teachers':
                        text_data = "Name|Department\nTeacher JHS|JHS\nTeacher SHS|SHS\nTeacher Both|Both"
                    elif module == 'classrooms':
                        text_data = "Name|Building|Type\nRoom JHS|JHS|Room\nRoom SHS|SHS|Room\nRoom Both|Both|Room"
                    elif module == 'sections':
                        text_data = "Name|Department|Grade Level|Track|Adviser|Room|Is Section A\nSec JHS|JHS|7||||No\nSec SHS|SHS|11||||No\nSec Both|Both|8||||No"
                    elif module == 'subjects':
                        text_data = "Name|Department|Duration|Requires Lab\nSubj JHS|JHS|60|No\nSubj SHS|SHS|60|No\nSubj Both|Both|60|No"
                    
                    request.form = {'text_data': text_data}
                    
                    with patch('app.current_user', mock_user):
                        resp = admin_import_preview(module)
                        data = resp.get_json()['data']
                        
                        for row in data:
                            dept = row.get('building') if module == 'classrooms' else row.get('department')
                            is_allowed = dept in allowed_depts
                            has_error = any('Unauthorized' in err for err in row.get('_errors', []))
                            
                            if is_allowed:
                                if has_error: print(f"[FAIL] {role} - {module} - {dept} (Preview): Erroneously rejected")
                                else: print(f"[PASS] {role} - {module} - {dept} (Preview)")
                            else:
                                if has_error and not row.get('_is_complete', True): print(f"[PASS] {role} - {module} - {dept} (Preview)")
                                else: print(f"[FAIL] {role} - {module} - {dept} (Preview): Erroneously allowed")

                for rejected_dept in rejected_depts:
                    with app.test_request_context(f'/admin/import/{module}/confirm', method='POST'):
                        tampered_row = {'name': f'Tampered {module} {rejected_dept}', '_status': 'new', '_is_complete': True, '_errors': []}
                        if module == 'teachers':
                            tampered_row['department'] = rejected_dept
                        elif module == 'classrooms':
                            tampered_row['building'] = rejected_dept
                            tampered_row['room_type'] = 'Room'
                        elif module == 'sections':
                            tampered_row['department'] = rejected_dept
                        elif module == 'subjects':
                            tampered_row['department'] = rejected_dept
                            
                        # Need request.json to work
                        setattr(request, 'json', {'data': [tampered_row]})
                        
                        with patch('app.current_user', mock_user):
                            # Ensure we don't commit to DB if something goes wrong by raising error
                            resp_confirm = admin_import_confirm(module)
                            confirm_data = resp_confirm.get_json()
                            skipped = confirm_data.get('skipped', 0)
                            errors = confirm_data.get('errors', [])
                            has_unauthorized = any('Unauthorized' in err for err in errors)
                            
                            if skipped == 1 and has_unauthorized:
                                print(f"[PASS] {role} - {module} - {rejected_dept} (Confirm Tampered)")
                            else:
                                print(f"[FAIL] {role} - {module} - {rejected_dept} (Confirm Tampered) -> {errors}")

if __name__ == '__main__':
    test_logic()
