from app import app, db
from models import Subject, TLEBatch

with app.app_context():
    subjects = Subject.query.filter(Subject.name.in_(['ICT', 'Food and Beverages', 'Animal Production'])).all()
    print("--- Subjects in DB ---")
    for s in subjects:
        print(f"Name: {s.name}")
        print(f"  is_tle_specialization: {s.is_tle_specialization} (type: {type(s.is_tle_specialization)})")
        print(f"  category: {s.category}")
        print(f"  data_status: {s.data_status}")
    
    print("\n--- Manual TLE Subject (if any) ---")
    manual_tle = Subject.query.filter(Subject.is_tle_specialization == True).all()
    for s in manual_tle:
        print(f"Name: {s.name}")
        print(f"  is_tle_specialization: {s.is_tle_specialization}")
        print(f"  category: {s.category}")
        print(f"  data_status: {s.data_status}")
