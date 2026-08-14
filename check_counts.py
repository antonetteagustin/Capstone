"""
Verify row counts across tables.
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
from app import app
from models import Section, Subject, Teacher, TeacherAssignmentTarget, Schedule, db

def run():
    with app.app_context():
        print(f"Teachers: {Teacher.query.count()}")
        print(f"Subjects: {Subject.query.count()}")
        print(f"Sections: {Section.query.count()}")
        print(f"Targets: {TeacherAssignmentTarget.query.count()}")
        print(f"Schedule: {Schedule.query.count()}")

if __name__ == '__main__':
    run()
