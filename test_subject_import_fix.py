import os
import io
import pandas as pd
from app import app, db, User, Subject

def test_subject_import():
    print("Initializing test environment...", flush=True)
    client = app.test_client()
    
    # Authenticate as admin
    with client.session_transaction() as sess:
        sess['_user_id'] = '1'
        sess['_fresh'] = True
        
    with app.app_context():
        # Clear subjects for clean test
        Subject.query.delete()
        db.session.commit()
        
        # 1. Create a multi-sheet Excel file with duplicate data
        df_sheet1 = pd.DataFrame([
            {'Subject Name': 'Subject A', 'Department': 'SHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 4, 'Grade Level': 11, 'Track': 'STEM'},
            {'Subject Name': 'Subject B', 'Department': 'JHS', 'Duration': 60, 'Requires Lab': 'No', 'TLE Specialization': 'No', 'Meetings Per Week': 5, 'Grade Level': 10, 'Track': ''}
        ])
        
        # Second sheet has EXACT SAME data to simulate the duplication bug
        df_sheet2 = df_sheet1.copy()
        
        excel_io = io.BytesIO()
        with pd.ExcelWriter(excel_io, engine='openpyxl') as writer:
            df_sheet1.to_excel(writer, index=False, sheet_name='Sheet1')
            df_sheet2.to_excel(writer, index=False, sheet_name='Backup')
            
        excel_io.seek(0)
        
        # 2. Preview Endpoint
        print("Sending to /preview...", flush=True)
        resp1 = client.post('/admin/import/subjects/preview', data={'file': (excel_io, 'test_subjects.xlsx')}, content_type='multipart/form-data')
        
        if not resp1.is_json:
            print("Error: Preview did not return JSON", flush=True)
            return
            
        data = resp1.json.get('data', [])
        parsed_count = len(data)
        
        print(f"Parsed row count: {parsed_count}", flush=True)
        
        # 3. Confirm Endpoint
        print("Sending to /confirm...", flush=True)
        valid_data = [r for r in data if r.get('_is_complete', False)]
        payload_count = len(valid_data)
        
        resp2 = client.post('/admin/import/subjects/confirm', json={'data': valid_data})
        
        # 4. Check DB Insertions
        inserted_count = Subject.query.count()
        
        print(f"Payload row count: {payload_count}", flush=True)
        print(f"Inserted row count: {inserted_count}", flush=True)
        
        if inserted_count == 2:
            print("Verdict: FIX SUCCESS", flush=True)
        else:
            print("Verdict: STILL BROKEN", flush=True)
            
if __name__ == '__main__':
    test_subject_import()
