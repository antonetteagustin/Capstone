from app import app, db, Section
import traceback
with app.app_context():
    try:
        s = Section(name='TestNullDept2', department=None, grade_level='7')
        db.session.add(s)
        db.session.commit()
        print("SUCCESS_NULL")
        db.session.delete(s)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print("FAIL_NULL")
        print(traceback.format_exc())
