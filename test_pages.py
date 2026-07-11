from app import app, db
from models import User

def run_tests():
    client = app.test_client()
    with app.app_context():
        # Ensure we are an admin to bypass role checks on the page
        user = User.query.filter_by(username='admin_test').first()
        if not user:
            user = User(username='admin_test', role='admin', is_super_admin=True)
            db.session.add(user)
            db.session.commit()
            
    with client.session_transaction() as sess:
        sess['_user_id'] = str(user.id)
        sess['_fresh'] = True

    results = []

    # Test /admin/subjects
    resp_subjects = client.get('/admin/subjects')
    if resp_subjects.status_code == 200:
        results.append("[PASS] /admin/subjects loads successfully")
    else:
        results.append(f"[FAIL] /admin/subjects returned {resp_subjects.status_code}")

    # Test /admin/sections
    resp_sections = client.get('/admin/sections')
    if resp_sections.status_code == 200:
        results.append("[PASS] /admin/sections loads successfully")
    else:
        results.append(f"[FAIL] /admin/sections returned {resp_sections.status_code}")

    for r in results:
        print(r)

if __name__ == '__main__':
    run_tests()
