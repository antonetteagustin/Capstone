import sys
import uuid
sys.path.append('.')
from app import app, db
from models import Subject, Track

def verify_track_subj_delete():
    with app.app_context():
        # Clean state for testing
        print("\n--- Testing Track Delete (Subject Track Dependency) ---")
        track = Track(name=f"Test Track Subj {uuid.uuid4()}", data_status='Complete')
        db.session.add(track)
        db.session.commit()
        
        subj = Subject(name=f"Test Subject SHS {uuid.uuid4()}", department="SHS", data_status='Complete', duration_mins=60)
        subj.tracks.append(track)
        db.session.add(subj)
        db.session.commit()
        
        try:
            db.session.delete(track)
            db.session.commit()
            print("Track deleted successfully.")
            
            # Check what happened to Subject
            db.session.expire_all()
            subj_after = db.session.get(Subject, subj.id)
            print(f"Subject tracks count: {len(subj_after.tracks)}")
            print(f"Subject data_status: {subj_after.data_status}")
            
        except Exception as e:
            print(f"Exception during track delete: {type(e).__name__} - {e}")
            db.session.rollback()

if __name__ == '__main__':
    verify_track_subj_delete()
