from app import app, admin_schedule_diagnostics
from models import User

with app.test_request_context('/admin/schedule/diagnostics'):
    with app.app_context():
        from flask_login import login_user
        admin_user = User.query.filter_by(role='admin').first()
        login_user(admin_user)
        
        response = admin_schedule_diagnostics()
        if response.status_code == 200:
            data = response.get_json()
            for issue in data.get('shs_issues', []):
                print(f"[{issue['confidence']}] {issue['subject']} (Section: {issue['section']}) - {issue['type']}")
                print(f"  Hint: {issue['hint']}")
                print(f"  Suggestions: {len(issue['suggestions'])}")
                for s in issue['suggestions']:
                    print(f"    - {s['name']} (Score: {s['score']})")
