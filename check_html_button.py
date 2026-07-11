import json
from bs4 import BeautifulSoup
from app import app, db
from models import Subject

def test():
    with app.app_context(), app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1'
        
        res_page = client.get('/admin/subjects')
        html = res_page.get_data(as_text=True)
        soup = BeautifulSoup(html, 'html.parser')
        
        # We imported a subject named "UI Imported TLE XXXX" in the previous script. Let's find any TLE subject.
        subj = Subject.query.filter_by(is_tle_specialization=True).first()
        if not subj:
            print("No TLE subjects found in DB.")
            return
            
        print(f"Testing with subject: {subj.name} (ID: {subj.id})")
        print(f"DB is_tle_specialization: {subj.is_tle_specialization}")
        
        row = soup.find('tr', {'data-name': subj.name})
        if not row:
            print("Row not found in HTML.")
            return
            
        btn = row.find('button', class_='edit-subject-btn')
        if not btn:
            print("Edit button not found in row.")
            return
            
        print("\nButton Data Attributes:")
        for attr in btn.attrs:
            if attr.startswith('data-'):
                print(f"  {attr} = '{btn[attr]}'")
                
if __name__ == '__main__':
    test()
