from app import app, db, User
from flask import json

def test_delete_all():
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    
    with app.test_client() as client:
        with app.app_context():
            admin = User.query.filter_by(role='admin').first()
            if not admin:
                print("No admin found.")
                return
        
        with client.session_transaction() as sess:
            sess['_user_id'] = str(admin.id)
            sess['_fresh'] = True
            
        for mod in ['teachers', 'classrooms', 'sections', 'subjects']:
            print(f"Triggering delete_all for {mod}...")
            response = client.post(f'/admin/{mod}/delete_all', 
                                   json={'confirmation': 'DELETE ALL'},
                                   headers={'X-Requested-With': 'XMLHttpRequest'})
            
            print(f"Status code ({mod}):", response.status_code)
            print(f"Response data ({mod}):", response.data.decode('utf-8'))

if __name__ == '__main__':
    test_delete_all()
