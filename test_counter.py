from app import app, db
from models import Subject, User

def test_ghost_payload():
    with app.app_context():
        sub = Subject.query.first()
        target_id = sub.id
        sub.duration_mins = 60
        db.session.commit()
        
        print(f"DATABASE BEFORE: Subject {target_id} duration_mins = {sub.duration_mins}")
        
        payload = {
            'selected_ids': [target_id],
            'dirty_fields': '["duration_mins"]',
            'duration_mins': '',
        }
        
    with app.test_client() as client:
        # Mock login by setting session
        with client.session_transaction() as sess:
            sess['_user_id'] = '1'
        
        headers = {'X-Requested-With': 'XMLHttpRequest'}
        res = client.post('/admin/bulk_edit/subjects', data=payload, headers=headers)
        
        print(f"\nRESPONSE JSON: {res.get_data(as_text=True)[:200]}...")
        print(f"SUCCESS MESSAGE IN JSON: {res.json.get('msg')}")
        
    with app.app_context():
        db.session.expire_all()
        sub_after = Subject.query.get(target_id)
        print(f"\nDATABASE AFTER: Subject {target_id} duration_mins = {sub_after.duration_mins}")

if __name__ == "__main__":
    test_ghost_payload()
