import sys
import traceback
sys.path.append('.')
from app import app, db
from models import Subject, Classroom, Teacher, Section, Track

def verify_dependencies():
    with app.app_context():
        # Clean state for testing
        print("--- Testing Classroom Delete (Subject Lab Dependency) ---")
        room = Classroom(name="Test Lab Room", room_type="Laboratory", building="JHS", data_status='Complete')
        db.session.add(room)
        db.session.commit()
        
        subj = Subject(name="Test Sci", department="JHS", requires_lab=True, lab_room_id=room.id, data_status='Complete', duration_mins=60)
        db.session.add(subj)
        db.session.commit()
        
        # Now delete classroom using the same logic as app.py
        try:
            # Code from app.py:
            Section.query.filter_by(room_id=room.id).update({'room_id': None})
            db.session.delete(room)
            db.session.commit()
            print("Classroom deleted successfully.")
            
            # Check what happened to Subject
            db.session.expire_all()
            subj_after = db.session.get(Subject, subj.id)
            print(f"Subject lab_room_id: {subj_after.lab_room_id}")
            print(f"Subject data_status: {subj_after.data_status}")
            
            # Is it orphaned?
            actual_room = db.session.get(Classroom, subj_after.lab_room_id) if subj_after.lab_room_id else None
            print(f"Orphaned reference? {subj_after.lab_room_id is not None and actual_room is None}")
            
        except Exception as e:
            print(f"Exception during delete: {e}")
            db.session.rollback()
            
        print("\n--- Testing Classroom Delete (Section Home Room Dependency) ---")
        room2 = Classroom(name="Test Home Room", room_type="Room", building="JHS", data_status='Complete')
        db.session.add(room2)
        db.session.commit()
        
        sec = Section(name="Test Section", department="JHS", grade_level="7", room_id=room2.id, data_status='Complete')
        db.session.add(sec)
        db.session.commit()
        
        try:
            Section.query.filter_by(room_id=room2.id).update({'room_id': None})
            db.session.delete(room2)
            db.session.commit()
            print("Classroom deleted successfully.")
            
            db.session.expire_all()
            sec_after = db.session.get(Section, sec.id)
            print(f"Section room_id: {sec_after.room_id}")
            print(f"Section data_status: {sec_after.data_status}")
        except Exception as e:
            print(f"Exception: {e}")
            db.session.rollback()

        print("\n--- Testing Teacher Delete (Section Adviser Dependency) ---")
        teacher = Teacher(name="Test Adviser", department="JHS", grade_levels="7", data_status="Complete")
        db.session.add(teacher)
        db.session.commit()
        
        sec2 = Section(name="Test Section 2", department="JHS", grade_level="7", adviser_id=teacher.id, data_status='Complete')
        db.session.add(sec2)
        db.session.commit()
        
        try:
            # Code from app.py delete_teacher
            Section.query.filter_by(adviser_id=teacher.id).update({'adviser_id': None})
            db.session.delete(teacher)
            db.session.commit()
            print("Teacher deleted successfully.")
            
            db.session.expire_all()
            sec2_after = db.session.get(Section, sec2.id)
            print(f"Section adviser_id: {sec2_after.adviser_id}")
            print(f"Section data_status: {sec2_after.data_status}")
        except Exception as e:
            print(f"Exception: {e}")
            db.session.rollback()

        print("\n--- Testing Teacher Delete (SHS Panel / is_hybrid etc Dependency) ---")
        # Is there any other dependency on teacher? TeacherGradeLevel cascades.
        
        print("\n--- Testing Track Delete (Section Track Dependency) ---")
        track = Track(name="Test Track", data_status='Complete')
        db.session.add(track)
        db.session.commit()
        
        sec3 = Section(name="Test Section SHS", department="SHS", grade_level="11", track_id=track.id, data_status='Complete')
        db.session.add(sec3)
        db.session.commit()
        
        try:
            # What does app.py do for delete_track? I need to check delete_track.
            # I will just delete it directly to see DB constraint
            # Wait, let me check if delete_track exists.
            # I will use Section.query.filter_by(track_id=track.id).update({'track_id': None})
            pass
        except:
            pass

if __name__ == '__main__':
    verify_dependencies()
