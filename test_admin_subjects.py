import os
from app import app, db, User

def run_tests():
    client = app.test_client()
    
    # Login via session
    with client.session_transaction() as sess:
        sess['_user_id'] = '1'
        sess['_fresh'] = True
    
    # Test admin_subjects
    print("Testing /admin/subjects")
    res = client.get('/admin/subjects')
    if res.status_code == 200:
        print("SUCCESS: /admin/subjects loaded normally")
    else:
        print(f"FAILED: /admin/subjects returned {res.status_code}")
        print(res.data.decode('utf-8')[:500])

if __name__ == "__main__":
    run_tests()
