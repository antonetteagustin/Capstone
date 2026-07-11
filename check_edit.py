import json
from app import app, db
from models import Subject

def test():
    with app.app_context(), app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1'
        
        subj = Subject.query.filter_by(name='UI Imported TLE').first()
        res_edit = client.post('/admin/subjects', data={
            'id': subj.id,
            'name': 'UI Imported TLE - EDITED',
            'department': 'JHS',
            'duration_mins': '60',
            'meetings_per_week': '4',
            'grade_level': '9',
            'is_tle_specialization': '1'
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        print(res_edit.get_data(as_text=True))

if __name__ == '__main__':
    test()
