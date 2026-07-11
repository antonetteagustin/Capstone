import sys
import json
from app import app, db, Teacher, Classroom, Section, Subject

def test_module(module, incomplete_data, complete_data):
    print(f"\n--- Testing {module.upper()} ---")
    with app.test_request_context():
        # First import with incomplete data
        from app import admin_import_preview, admin_import_confirm
        from flask import request
        
        print("1. First import with incomplete data")
        with app.test_client() as client:
            with client.session_transaction() as sess:
                sess['_user_id'] = '1' # admin
                sess['_fresh'] = True
            
            # Since admin_import_preview checks current_user.role, we need a better way to mock it
            # Let's bypass the route and just test the logic directly or use the test client with login
            pass

# Using test client with login
def run_tests():
    from app import User
    with app.app_context():
        # Ensure admin user exists
        admin = User.query.filter_by(username='admin').first()
        if not admin:
            from werkzeug.security import generate_password_hash
            admin = User(username='admin', password=generate_password_hash('admin'), role='admin')
            db.session.add(admin)
            db.session.commit()

    client = app.test_client()
    # Login
    response = client.post('/login', data=dict(
        username='admin',
        password='123' # Assuming default or we can just mock the session
    ), follow_redirects=True)
    
    # Or even better, just run the logic directly by bypassing login if it's too complex.
    pass

if __name__ == '__main__':
    run_tests()
