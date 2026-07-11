from app import app, db, is_complete
from models import Subject

with app.app_context():
    s = Subject(name='test_subj_123', department='JHS', duration_mins=60, requires_lab=False, meetings_per_week=4, grade_level='', track='')
    db.session.add(s)
    db.session.flush()
    print(f"is_complete: {is_complete(s)}")
    s.data_status = 'Complete' if is_complete(s) else 'Incomplete'
    db.session.commit()
    print(f"data_status: {s.data_status}")
