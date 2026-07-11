from app import app, db
from models import Section, Classroom, Teacher

with app.app_context():
    # 1. Create Teacher incomplete
    t = Teacher(name='John Progressive', department='')
    db.session.add(t)
    db.session.flush()
    t.data_status = 'Incomplete'
    
    # 2. Add department
    t.department = 'JHS'
    t.data_status = 'Complete'
    
    db.session.commit()
    print("Test passed! Models can handle empty department and update.")
