import os
from app import app, db, Section

with app.app_context():
    try:
        test_sec = Section(name='TestNullDept', department=None, grade_level='7')
        db.session.add(test_sec)
        db.session.commit()
        print("Success! Schema allows NULL.")
        db.session.delete(test_sec)
        db.session.commit()
    except Exception as e:
        print("Failed! Schema does not allow NULL:")
        print(e)
