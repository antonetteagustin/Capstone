from app import app, db
from models import Subject
with app.app_context():
    for s in Subject.query.filter_by(name='Incomplete Subject New').all():
        print(f"ID: {s.id}, Name: {s.name}, Data Status: {s.data_status}")
