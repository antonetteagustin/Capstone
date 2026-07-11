import os
from app import app, db, Subject, Track, Section
from scheduler import generate_schedule

def run_tests():
    print("=== FINAL SHS MULTI-TRACK CHECKBOX UI VERIFICATION ===", flush=True)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1' # admin
            sess['_fresh'] = True
            
        with app.app_context():
            # Seed tracks if empty
            for t_name in ['STEM', 'ABM', 'HUMSS']:
                if not Track.query.filter_by(name=t_name).first():
                    db.session.add(Track(name=t_name))
            db.session.commit()
                
            stem = Track.query.filter_by(name='STEM').first()
            abm = Track.query.filter_by(name='ABM').first()
            humss = Track.query.filter_by(name='HUMSS').first()
            tracks_all = Track.query.all()
            
            import uuid
            uid = str(uuid.uuid4())[:6]
            
            # --- 1. Manual Add ---
            add_data = {
                'name': f'Test Subject Multi {uid}',
                'department': 'SHS',
                'grade_level': ['11'],
                'duration_mins': '60',
                'track_select': [str(stem.id), str(abm.id)]
            }
            client.post('/admin/subjects', data=add_data, headers={'X-Requested-With': 'XMLHttpRequest'})
            subj1 = Subject.query.filter_by(name=f'Test Subject Multi {uid}').first()
            t_names1 = [t.name for t in subj1.tracks]
            print(f"[1] Manual Add (STEM+ABM): {'PASS' if 'STEM' in t_names1 and 'ABM' in t_names1 else 'FAIL'}", flush=True)

            # --- 2. Individual Edit ---
            # Unchecking all tracks means passing NO 'track_select' in data
            edit_data = {
                'id': subj1.id,
                'name': f'Test Subject Multi Edited {uid}',
                'department': 'SHS',
                'grade_level': ['11'],
                'duration_mins': '60'
                # track_select explicitly omitted (simulate unchecking all checkboxes)
            }
            client.post(f'/admin/subjects/edit/{subj1.id}', data=edit_data, headers={'X-Requested-With': 'XMLHttpRequest'})
            db.session.refresh(subj1)
            t_names2 = [t.name for t in subj1.tracks]
            print(f"[2] Individual Edit (Uncheck All): {'PASS' if len(t_names2) == 0 else 'FAIL'}", flush=True)

            # --- 3. Bulk Edit ---
            subj2 = Subject(name=f'Subj Bulk 1 {uid}', department='SHS', duration_mins=60)
            subj3 = Subject(name=f'Subj Bulk 2 {uid}', department='SHS', duration_mins=60)
            db.session.add_all([subj2, subj3])
            db.session.commit()
            
            # Assign HUMSS via bulk edit
            bulk_assign = {
                'selected_ids': [subj2.id, subj3.id],
                'dirty_fields': '["track_select"]',
                'track_select': [str(humss.id)]
            }
            client.post('/admin/bulk_edit/subjects', data=bulk_assign, headers={'X-Requested-With': 'XMLHttpRequest'})
            db.session.refresh(subj2)
            db.session.refresh(subj3)
            pass_assign = ('HUMSS' in [t.name for t in subj2.tracks] and 'HUMSS' in [t.name for t in subj3.tracks])
            
            # Clear all tracks via bulk edit
            bulk_clear = {
                'selected_ids': [subj2.id, subj3.id],
                'dirty_fields': '["track_select"]',
                'track_select': ['clear_all']
            }
            client.post('/admin/bulk_edit/subjects', data=bulk_clear, headers={'X-Requested-With': 'XMLHttpRequest'})
            db.session.refresh(subj2)
            db.session.refresh(subj3)
            pass_clear = (len(subj2.tracks) == 0 and len(subj3.tracks) == 0)
            print(f"[3] Bulk Edit (Assign HUMSS + Clear All): {'PASS' if pass_assign and pass_clear else 'FAIL'}", flush=True)

            # --- 4. All-Tracks Scenario ---
            mil = Subject(name=f'MIL {uid}', department='SHS', duration_mins=60, grade_level='11,12')
            mil.tracks = tracks_all
            db.session.add(mil)
            
            # Add some dummy sections for different tracks
            s_stem = Section(name=f'S-STEM {uid}', department='SHS', grade_level='11', track_id=stem.id)
            s_abm = Section(name=f'S-ABM {uid}', department='SHS', grade_level='11', track_id=abm.id)
            s_humss = Section(name=f'S-HUMSS {uid}', department='SHS', grade_level='11', track_id=humss.id)
            db.session.add_all([s_stem, s_abm, s_humss])
            db.session.commit()
            
            try:
                generate_schedule(phase='shs', progress_callback=lambda p, m: None, diagnostic_mode=True)
                print(f"[4] All-Tracks Generation: PASS", flush=True)
            except Exception as e:
                print(f"[4] All-Tracks Generation: FAIL ({e})", flush=True)

            # --- 5. JHS Compatibility ---
            add_jhs = {
                'name': f'JHS Math {uid}',
                'department': 'JHS',
                'grade_level': ['7'],
                'duration_mins': '60'
                # track_select omitted because JS disables/hides it
            }
            client.post('/admin/subjects', data=add_jhs, headers={'X-Requested-With': 'XMLHttpRequest'})
            jhs_sub = Subject.query.filter_by(name=f'JHS Math {uid}').first()
            print(f"[5] JHS Compatibility (No Tracks): {'PASS' if len(jhs_sub.tracks) == 0 else 'FAIL'}", flush=True)

if __name__ == '__main__':
    run_tests()
