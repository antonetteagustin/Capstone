import os
import json
from app import app, db
from models import User

def test_delete_and_import():
    with app.test_client() as client:
        # 1. Login as admin
        client.post('/login', data={'username': 'admin_jhs', 'password': 'password123'}) # Wait, superadmin required for delete_all
        # Need superadmin
        superadmin = User.query.filter_by(role='admin', is_super_admin=True).first()
        if not superadmin:
            print("No superadmin found!")
            return
            
        client.post('/login', data={'username': superadmin.username, 'password': 'password123'})

        # 2. Count before
        count_before = db.session.execute(db.text('SELECT count(*) FROM subject_track')).scalar()
        print(f"subject_track count BEFORE delete: {count_before}")

        # 3. Call Delete All
        resp = client.post('/admin/subjects/delete_all', json={'confirmation': 'DELETE ALL'})
        print("Delete All response:", resp.get_json())

        # 4. Count after
        count_after = db.session.execute(db.text('SELECT count(*) FROM subject_track')).scalar()
        print(f"subject_track count AFTER delete: {count_after}")

        # 5. Re-import
        # Wait, how to import? The import is typically a POST to /admin/import/subjects/confirm with JSON data.
        # It's easier to just call the confirm endpoint with parsed Excel data, or mock it?
        # Actually, I can use the existing `populate_test_case.py` or similar to just read the excel and hit preview then confirm.
        pass

if __name__ == '__main__':
    test_delete_and_import()
