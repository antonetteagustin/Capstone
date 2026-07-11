import json
from bs4 import BeautifulSoup
from app import app, db
from models import Subject

def test():
    with app.app_context(), app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1'
        
        subjects_to_check = ['Animal Production', 'ICT', 'Food and Beverages']
        
        print("=== 1. DATABASE VERIFICATION ===")
        for name in subjects_to_check:
            subj = Subject.query.filter_by(name=name).first()
            if subj:
                print(f"[{name}] is_tle_specialization: {subj.is_tle_specialization}")
                print(f"[{name}] requires_lab: {subj.requires_lab}")
            else:
                print(f"[{name}] NOT FOUND IN DB")
        
        print("\n=== 2. HTML RENDERING VERIFICATION ===")
        res = client.get('/admin/subjects')
        html = res.get_data(as_text=True)
        soup = BeautifulSoup(html, 'html.parser')
        
        for name in subjects_to_check:
            row = soup.find('tr', {'data-name': name})
            if not row:
                print(f"[{name}] Row not found in HTML.")
                continue
                
            btn = row.find('button', class_='edit-subject-btn')
            if not btn:
                print(f"[{name}] Edit button not found.")
                continue
            
            print(f"[{name}] data-is_tle_specialization: '{btn.get('data-is_tle_specialization')}'")
            print(f"[{name}] data-requires_lab: '{btn.get('data-requires_lab')}'")

if __name__ == '__main__':
    test()
