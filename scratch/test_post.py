import os
import sys

# Add app directory to path
sys.path.append(r'c:\Users\82XM011NPH\Downloads\June 5')

from app import app, db
from models import Subject
from flask_login import login_user
from models import User

def test_edit_post():
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    
    with app.test_client() as client:
        with app.app_context():
            # Create a dummy admin user
            admin = User.query.filter_by(role='admin').first()
            if not admin:
                print("No admin user found.")
                return
            
            with client.session_transaction() as sess:
                sess['_user_id'] = str(admin.id)
                sess['_fresh'] = True
            
            sub = Subject.query.first()
            print(f"Before edit: Subject {sub.name}, requires_lab={sub.requires_lab}")
            
            # Mock the frontend FormData payload exactly
            # We assume user is trying to CHECK the requires_lab checkbox
            data = {
                'id': sub.id,
                'name': sub.name,
                'department': sub.department,
                'duration_mins': sub.duration_mins,
                'meetings_per_week': sub.meetings_per_week,
                'grade_level': '7,8,9,10',
                'requires_lab': '1' # Checkbox checked
            }
            
            print("Sending POST request to edit_subject...")
            response = client.post(
                f'/admin/subjects/edit/{sub.id}',
                data=data,
                headers={'X-Requested-With': 'XMLHttpRequest'}
            )
            
            print(f"Response status: {response.status_code}")
            
            # Check DB again
            db.session.remove() # clear session to get fresh object
            sub_after = Subject.query.get(sub.id)
            print(f"After edit: Subject {sub_after.name}, requires_lab={sub_after.requires_lab}")

test_edit_post()
