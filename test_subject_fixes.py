import json
from app import app, db
from models import Subject

def test():
    with app.app_context(), app.test_client() as client:
        # Mock login
        with client.session_transaction() as sess:
            sess['_user_id'] = '1' # Assuming user 1 is admin
        
        print("--- Testing Import TLE Subject ---")
        text_data = "Imported TLE Subj|JHS|60|No|4|9||Yes"
        res_parse = client.post('/admin/import/subjects/preview', data={
            'text_data': text_data
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        parsed = res_parse.get_json()
        if parsed is None:
            print(res_parse.get_data(as_text=True))
            return
            
        raw_rows = parsed['data']
        
        # Now confirm import
        res_confirm = client.post('/admin/import/subjects/confirm', json={
            'module': 'subjects',
            'data': raw_rows
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        subj2 = Subject.query.filter_by(name='Imported TLE Subj').first()
        print(f"Imported Subject '{subj2.name}': is_tle_specialization = {subj2.is_tle_specialization}, data_status = {subj2.data_status}")

        print("\n--- Testing Curriculum Table Render ---")
        res_page = client.get('/admin/subjects')
        html = res_page.get_data(as_text=True)
        
        if 'TLE System' in html:
            count = html.count('TLE System')
            print(f"Success: Found {count} 'TLE System' badge(s) in the HTML response.")
        else:
            print("Failed to find TLE badge in HTML.")
            
        import re
        m = re.search(r'data-status="([^"]+)".*?data-name="Incomplete Subject New"', html, re.DOTALL | re.IGNORECASE)
        if not m:
            m = re.search(r'data-name="Incomplete Subject New".*?data-status="([^"]+)"', html, re.DOTALL | re.IGNORECASE)
        if m:
            print(f"UI Status for 'Incomplete Subject New': {m.group(1)}")

if __name__ == '__main__':
    test()
