import sys
import uuid
sys.path.append('.')
from app import app, db
from models import Section, Track

def verify_track_delete():
    with app.app_context():
        # Clean state for testing
        print("\n--- Testing Track Delete (Section Track Dependency) ---")
        track = Track(name=f"Test Track Delete {uuid.uuid4()}", data_status='Complete')
        db.session.add(track)
        db.session.commit()
        
        sec = Section(name=f"Test Section SHS {uuid.uuid4()}", department="SHS", grade_level="11", track_id=track.id, data_status='Complete')
        db.session.add(sec)
        db.session.commit()
        
        try:
            # Code from app.py delete_track
            db.session.delete(track)
            db.session.commit()
            print("Track deleted successfully. (Wait, didn't throw IntegrityError?)")
            
            # Check what happened to Section
            db.session.expire_all()
            sec_after = db.session.get(Section, sec.id)
            print(f"Section track_id: {sec_after.track_id}")
            print(f"Section data_status: {sec_after.data_status}")
            
            # Is it orphaned?
            actual_track = db.session.get(Track, sec_after.track_id) if sec_after.track_id else None
            print(f"Orphaned reference? {sec_after.track_id is not None and actual_track is None}")
            
        except Exception as e:
            print(f"Exception during track delete: {type(e).__name__} - {e}")
            db.session.rollback()

if __name__ == '__main__':
    verify_track_delete()
