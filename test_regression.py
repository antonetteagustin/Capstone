import sys
import unittest
import json
import uuid
sys.path.append('.')
from app import app, db
from models import Section, Teacher, Classroom, Subject, Track, Schedule, Setting

class TestRegression(unittest.TestCase):
    def setUp(self):
        self.app = app.test_client()
        app.config['TESTING'] = True
        self.ctx = app.app_context()
        self.ctx.push()
        
        # Log in as admin
        with self.app.session_transaction() as sess:
            sess['_user_id'] = '1'
            
    def tearDown(self):
        self.ctx.pop()
        
    def test_lifecycle_subject_room(self):
        # Create a room
        room = Classroom(name=f"Room {uuid.uuid4()}", room_type="Laboratory", building="JHS", data_status='Complete')
        db.session.add(room)
        db.session.commit()
        
        # Create a subject that requires it
        subj = Subject(name=f"Subj {uuid.uuid4()}", department="JHS", requires_lab=True, lab_room_id=room.id, data_status='Complete', duration_mins=60, grade_level='7', meetings_per_week=4)
        db.session.add(subj)
        db.session.commit()
        
        self.assertEqual(subj.data_status, 'Complete')
        
        # Delete room
        res = self.app.get(f'/admin/classrooms/delete/{room.id}')
        
        # Fetch subject again
        db.session.expire_all()
        subj = db.session.get(Subject, subj.id)
        
        # Verify it became Incomplete
        self.assertEqual(subj.lab_room_id, None)
        self.assertEqual(subj.data_status, 'Incomplete')
        
    def test_lifecycle_section_teacher(self):
        # Create a teacher
        teacher = Teacher(name=f"Teacher {uuid.uuid4()}", department="JHS")
        db.session.add(teacher)
        db.session.commit()
        
        # Create a section
        sec = Section(name=f"Sec {uuid.uuid4()}", department="JHS", grade_level="7", adviser_id=teacher.id)
        db.session.add(sec)
        db.session.commit()
        
        # Add completeness
        sec.data_status = 'Complete'
        db.session.commit()
        
        # Delete teacher
        res = self.app.get(f'/admin/teachers/delete/{teacher.id}')
        
        # Fetch section again
        db.session.expire_all()
        sec = db.session.get(Section, sec.id)
        
        # Verify it became Incomplete
        self.assertEqual(sec.adviser_id, None)
        self.assertEqual(sec.data_status, 'Incomplete')
        
    def test_lifecycle_track_section(self):
        # Create a track
        track = Track(name=f"Track {uuid.uuid4()}")
        db.session.add(track)
        db.session.commit()
        
        # Create a section
        sec = Section(name=f"Sec {uuid.uuid4()}", department="SHS", grade_level="11", track_id=track.id)
        db.session.add(sec)
        db.session.commit()
        
        sec.data_status = 'Complete'
        db.session.commit()
        
        # Delete track
        res = self.app.post(f'/admin/tracks/delete/{track.id}')
        
        # Fetch section again
        db.session.expire_all()
        sec = db.session.get(Section, sec.id)
        
        # Verify it became Incomplete
        self.assertEqual(sec.track_id, None)
        self.assertEqual(sec.data_status, 'Incomplete')
        
    def test_ajax_response_completeness(self):
        # Add a teacher with missing fields (e.g. no subjects)
        payload = {
            'name': f"Teacher {uuid.uuid4()}",
            'department': 'JHS',
            # missing subjects, max hours etc.
        }
        res = self.app.post('/admin/teachers', data=payload, headers={'X-Requested-With': 'XMLHttpRequest'})
        data = json.loads(res.data)
        self.assertTrue(data['success'])
        self.assertIn('badge-incomplete', data['row_html'])
        
if __name__ == '__main__':
    unittest.main()
