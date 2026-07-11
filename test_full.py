import os
import io
import pandas as pd
from app import app, db, Subject, Teacher, Section
import sqlalchemy as sa
from scheduler import generate_schedule
from models import ScheduleRun, Schedule

def execute_verification():
    print("=== FINAL INDEPENDENT VERIFICATION ===", flush=True)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1' # admin
            sess['_fresh'] = True
            
        with app.app_context():
            # Clean Slate Before We Start
            db.session.execute(db.text('DELETE FROM subject_track'))
            Subject.query.delete()
            Teacher.query.delete()
            db.session.commit()
            
            # Step 1: Prepare payload
            df_shs = pd.DataFrame([
                {'Subject Name': 'Gen Chem 1', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'STEM'},
                {'Subject Name': 'BCHS', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'STEM'},
                {'Subject Name': 'OHSP', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'HUMSS'},
                {'Subject Name': 'MIL', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'STEM, ABM'}
            ])
            excel_io = io.BytesIO()
            with pd.ExcelWriter(excel_io, engine='openpyxl') as writer:
                df_shs.to_excel(writer, index=False)
            excel_io.seek(0)
            
            # Seed Import
            resp_preview = client.post('/admin/import/subjects/preview', data={'file': (excel_io, 'test.xlsx')}, content_type='multipart/form-data')
            valid_data = [r for r in resp_preview.json.get('data', []) if r.get('_is_complete', False)]
            client.post('/admin/import/subjects/confirm', json={'data': valid_data})
            
            # Step 2: Record counts
            count_subj = Subject.query.count()
            count_track = db.session.execute(db.text('SELECT count(*) FROM subject_track')).scalar()
            print(f"[STEP 1&2] Initial Seed: {count_subj} subjects, {count_track} subject_track rows.", flush=True)
            
            # Step 3 & 4: Execute Delete All and Verify
            client.post('/admin/subjects/delete_all', json={'confirmation': 'DELETE ALL'})
            count_subj_after = Subject.query.count()
            count_track_after = db.session.execute(db.text('SELECT count(*) FROM subject_track')).scalar()
            print(f"[STEP 3&4] After Delete All: {count_subj_after} subjects, {count_track_after} subject_track rows.", flush=True)
            
            # Step 5 & 6: Re-import
            excel_io_2 = io.BytesIO()
            with pd.ExcelWriter(excel_io_2, engine='openpyxl') as writer:
                df_shs.to_excel(writer, index=False)
            excel_io_2.seek(0)
            
            resp_preview_2 = client.post('/admin/import/subjects/preview', data={'file': (excel_io_2, 'test.xlsx')}, content_type='multipart/form-data')
            valid_data_2 = [r for r in resp_preview_2.json.get('data', []) if r.get('_is_complete', False)]
            resp_confirm = client.post('/admin/import/subjects/confirm', json={'data': valid_data_2})
            res = resp_confirm.json
            print(f"[STEP 5&6] Re-import Results: {res.get('inserted')} created, {res.get('skipped')} skipped, {len(res.get('errors', []))} errors.", flush=True)
            
            # Step 7: Test Single Deletion
            # Assign 'Gen Chem 1' to a dummy teacher
            t = Teacher(name="Mr. Test", subjects="Gen Chem 1, OHSP")
            db.session.add(t)
            db.session.commit()
            
            mil_subject = Subject.query.filter_by(name='Gen Chem 1').first()
            resp_delete_blocked = client.get(f'/admin/subjects/delete/{mil_subject.id}', headers={'X-Requested-With': 'XMLHttpRequest'})
            blocked_json = resp_delete_blocked.json
            print(f"[STEP 7a] Blocked Deletion: success={blocked_json.get('success')}, error={blocked_json.get('error')}", flush=True)
            
            # Unassign and retry
            t.subjects = "OHSP"
            db.session.commit()
            
            resp_delete_allowed = client.get(f'/admin/subjects/delete/{mil_subject.id}', headers={'X-Requested-With': 'XMLHttpRequest'})
            allowed_json = resp_delete_allowed.json
            print(f"[STEP 7b] Allowed Deletion: success={allowed_json.get('success')}", flush=True)
            
            remaining_mil = Subject.query.filter_by(name='Gen Chem 1').first()
            mil_track_count = db.session.execute(db.text(f"SELECT count(*) FROM subject_track WHERE subject_id={mil_subject.id}")).scalar()
            print(f"[STEP 7c] Verify Single Delete DB State: Gen Chem 1 exists={bool(remaining_mil)}, orphaned tracks={mil_track_count}", flush=True)
            
            # Step 8 & 9: SHS Schedule Generation
            try:
                Schedule.query.delete()
                db.session.commit()
                generate_schedule(phase='shs', progress_callback=lambda p, m: None, diagnostic_mode=False)
                run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
                scheds = Schedule.query.filter_by(run_id=run.id).count() if run else 0
                print(f"[STEP 8&9] Schedule Generation Complete. Total schedules: {scheds}", flush=True)
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[STEP 8&9] Schedule Generation FAILED: {e}", flush=True)

if __name__ == '__main__':
    execute_verification()
