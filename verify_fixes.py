import os
import io
import pandas as pd
from app import app, db, Subject
import sqlalchemy as sa

def verify_fix():
    print("=== ORPHAN FIX VERIFICATION ===", flush=True)
    with app.test_client() as client:
        # Authenticate as superadmin
        with client.session_transaction() as sess:
            sess['_user_id'] = '1' # admin is user 1 usually
            sess['_fresh'] = True
            
        with app.app_context():
            # 1. Count before
            count_before = db.session.execute(db.text('SELECT count(*) FROM subject_track')).scalar()
            print(f"[1] subject_track row count BEFORE delete: {count_before}", flush=True)
            
            # 2. Call delete all
            resp = client.post('/admin/subjects/delete_all', json={'confirmation': 'DELETE ALL'})
            if resp.status_code == 200:
                print("[2] Delete All execution: SUCCESS", flush=True)
            else:
                print(f"[2] Delete All execution: FAILED ({resp.status_code}) - {resp.get_data(as_text=True)}", flush=True)
                
            # 3. Count after
            count_after = db.session.execute(db.text('SELECT count(*) FROM subject_track')).scalar()
            print(f"[3] subject_track row count AFTER delete: {count_after}", flush=True)
            
            # 4. Import test subjects that previously failed
            df_shs = pd.DataFrame([
                {'Subject Name': 'Gen Chem 1', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'STEM'},
                {'Subject Name': 'BCHS', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'STEM'},
                {'Subject Name': 'OHSP', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'HUMSS'},
                {'Subject Name': 'MIL', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'STEM'}
            ])
            
            excel_io = io.BytesIO()
            with pd.ExcelWriter(excel_io, engine='openpyxl') as writer:
                df_shs.to_excel(writer, index=False)
            excel_io.seek(0)
            
            # Preview
            resp_preview = client.post('/admin/import/subjects/preview', data={'file': (excel_io, 'test.xlsx')}, content_type='multipart/form-data')
            preview_data = resp_preview.json.get('data', [])
            print(f"Preview rows: {len(preview_data)}")
            valid_data = [r for r in preview_data if r.get('_is_complete', False)]
            print(f"Valid rows: {len(valid_data)}")
            for idx, r in enumerate(preview_data):
                if not r.get('_is_complete', False):
                    print(f"Row {idx} errors: {r.get('_errors')}")
            
            # Confirm
            resp_confirm = client.post('/admin/import/subjects/confirm', json={'data': valid_data})
            res = resp_confirm.json
            
            print(f"[4] Import Results:", flush=True)
            print(f"    Created:  {res.get('inserted')}", flush=True)
            print(f"    Skipped:  {res.get('skipped')}", flush=True)
            print(f"    Errors:   {len(res.get('errors', []))}", flush=True)
            for err in res.get('errors', []):
                print(f"       -> {err}", flush=True)
                
            if res.get('skipped') == 0 and res.get('inserted') == 4:
                print("\n[PASS] No UNIQUE constraint failures. Re-import successful.", flush=True)
            else:
                print("\n[FAIL] Some rows were skipped or failed.", flush=True)

if __name__ == '__main__':
    verify_fix()
