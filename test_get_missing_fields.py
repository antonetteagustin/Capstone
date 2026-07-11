from app import app, get_missing_fields
from models import Subject, Section, Track

def test_missing_fields():
    with app.app_context():
        results = []
        track = Track(name="TEST_TRACK")
        
        # Test Section without track
        sec_no_track = Section(name="S1", department="SHS", grade_level="11")
        missing_sec_no_track = get_missing_fields(sec_no_track)
        results.append(("Section (SHS) without track", "Track" in missing_sec_no_track))
        
        # Test Section with track
        sec_with_track = Section(name="S2", department="SHS", grade_level="11", track=track)
        missing_sec_with_track = get_missing_fields(sec_with_track)
        results.append(("Section (SHS) with track", "Track" not in missing_sec_with_track))
        
        # Test Subject without track
        sub_no_track = Subject(name="Sub1", department="SHS", duration_mins=60)
        missing_sub_no_track = get_missing_fields(sub_no_track)
        results.append(("Subject (SHS) without track", "Track" in missing_sub_no_track))
        
        # Test Subject with track
        sub_with_track = Subject(name="Sub2", department="SHS", duration_mins=60, tracks=[track])
        missing_sub_with_track = get_missing_fields(sub_with_track)
        results.append(("Subject (SHS) with track", "Track" not in missing_sub_with_track))

        for name, passed in results:
            print(f"[{'PASS' if passed else 'FAIL'}] {name}")

if __name__ == '__main__':
    test_missing_fields()
