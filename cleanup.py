import sys
sys.path.insert(0, '.')
from app import app, db
from models import User
with app.app_context():
    User.query.filter(User.username.like('test_usr_%')).delete(synchronize_session=False)
    db.session.commit()
    print('Cleaned up')
