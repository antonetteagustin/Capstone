from app import app, admin_schedule_diagnostics
from models import User

with app.test_request_context('/admin/schedule/diagnostics'):
    # Mock current user as admin
    with app.app_context():
        from flask_login import login_user
        admin_user = User.query.filter_by(role='admin').first()
        if admin_user:
            login_user(admin_user)
        
        response = admin_schedule_diagnostics()
        if response.status_code == 200:
            data = response.get_json()
            for issue in data.get('shs_issues', []):
                if issue['subject'] in ['Physcial Science', 'Gen Bio 2', 'Programming', 'USCP']:
                    print(f"[{issue['confidence']}] {issue['subject']} - {issue['type']}")
                    print(f"  Hint: {issue['hint']}")
                    print(f"  Suggestions:")
                    for s in issue['suggestions']:
                        print(f"    - {s['name']} (Score: {s['score']})")
        else:
            print("Failed", status_code)
