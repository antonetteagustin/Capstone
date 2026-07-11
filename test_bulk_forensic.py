import sys
import json
import logging
sys.path.append('.')

from app import app, db
from models import Subject, User

def run_test():
    with app.app_context():
        # Setup fake login
        admin = User.query.filter_by(role='admin').first()
        if not admin:
            print("No admin user found.")
            return

        subjects = Subject.query.limit(2).all()
        if not subjects:
            print("No subjects found.")
            return
            
        print("--- BEFORE ---")
        for s in subjects:
            print(f"ID: {s.id}, Name: {s.name}, Dept: {s.department}, Duration: {s.duration_mins}, Version: {s.data_version}")
            
        subject_ids = [str(s.id) for s in subjects]
        
        # Prepare form data
        form_data = {
            'selected_ids': subject_ids,
            'dirty_fields': json.dumps(['duration_mins']),
            'duration_mins': '120',
            # 'is_master' and other fields...
        }
        for s in subjects:
            form_data[f'versions_{s.id}'] = str(s.data_version)

        print("\n--- REQUEST PAYLOAD ---")
        print(form_data)
        
        with app.test_client() as client:
            with client.session_transaction() as sess:
                sess['_user_id'] = str(admin.id)
                sess['_fresh'] = True
            
            # Send AJAX POST
            response = client.post('/admin/bulk_edit/subjects', 
                                   data=form_data, 
                                   headers={'X-Requested-With': 'XMLHttpRequest'})
            
            print(f"\n--- RESPONSE (Status: {response.status_code}) ---")
            print(response.get_data(as_text=True))
            
        print("\n--- AFTER ---")
        # We need to query again
        db.session.expire_all()
        subjects_after = Subject.query.filter(Subject.id.in_(subject_ids)).all()
        for s in subjects_after:
            print(f"ID: {s.id}, Name: {s.name}, Dept: {s.department}, Duration: {s.duration_mins}, Version: {s.data_version}")

if __name__ == '__main__':
    run_test()
