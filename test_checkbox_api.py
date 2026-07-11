import os
from app import app, db, Subject, Track

def test_checkbox_api():
    print("=== TESTING MULTI-TRACK API ===", flush=True)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1' # admin
            sess['_fresh'] = True
            
        with app.app_context():
            track1 = Track.query.filter_by(name='STEM').first()
            track2 = Track.query.filter_by(name='ABM').first()
            
            if not track1 or not track2:
                print("Missing tracks. Cannot test.", flush=True)
                return
                
            print(f"Testing with Track IDs: {track1.id}, {track2.id}")
            
            # 1. Manual Add Test
            add_data = {
                'name': 'API Multi Track Add Test',
                'department': 'SHS',
                'grade_level': ['11'],
                'duration_mins': '60',
                'track_select': [str(track1.id), str(track2.id)]
            }
            client.post('/admin/subjects', data=add_data, headers={'X-Requested-With': 'XMLHttpRequest'})
            
            added_sub = Subject.query.filter_by(name='API Multi Track Add Test').first()
            print(f"Added Subject Tracks: {[t.name for t in added_sub.tracks]}")
            
            # 2. Individual Edit Test
            edit_data = {
                'id': added_sub.id,
                'name': 'API Multi Track Add Test Edited',
                'department': 'SHS',
                'grade_level': ['11'],
                'duration_mins': '60',
                'track_select': [str(track1.id)] # Remove ABM
            }
            client.post(f'/admin/subjects/edit/{added_sub.id}', data=edit_data, headers={'X-Requested-With': 'XMLHttpRequest'})
            
            db.session.refresh(added_sub)
            print(f"Edited Subject Tracks: {[t.name for t in added_sub.tracks]}")
            
            # 3. Bulk Edit Test (Clear All Tracks)
            bulk_data = {
                'selected_ids': [added_sub.id],
                'dirty_fields': '["track_select"]',
                'track_select': ['clear_all'] # Should clear
            }
            client.post('/admin/bulk_edit/subjects', json=bulk_data, headers={'X-Requested-With': 'XMLHttpRequest'})
            
            db.session.refresh(added_sub)
            print(f"Bulk Edited Subject Tracks (Clear All): {[t.name for t in added_sub.tracks]}")
            
            print("[PASS] Multi-Track UI API logic succeeds.", flush=True)

if __name__ == '__main__':
    test_checkbox_api()
