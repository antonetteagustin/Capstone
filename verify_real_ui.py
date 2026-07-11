import json
import random
from app import app, db
from models import Subject

def test():
    with app.app_context(), app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1'
        
        # Test 1
        name1 = f'Test UI Incomplete {random.randint(1000, 9999)}'
        client.post('/admin/subjects', data={
            'name': name1,
            'department': 'JHS',
            'duration_mins': '60',
            'meetings_per_week': '4',
            'requires_lab': '',
            'is_tle_specialization': ''
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        subj1 = Subject.query.filter_by(name=name1).first()
        print(f"Test 1 - Add Subject:")
        print(f"  Name: {subj1.name}")
        print(f"  Grade Level: '{subj1.grade_level}'")
        print(f"  Status: {subj1.data_status}")

        # Test 2
        name2 = f'UI Imported TLE {random.randint(1000, 9999)}'
        text_data = f"{name2}|JHS|60|No|4|9||Yes"
        res_parse = client.post('/admin/import/subjects/preview', data={
            'text_data': text_data
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        raw_rows = res_parse.get_json()['data']
        client.post('/admin/import/subjects/confirm', json={
            'module': 'subjects',
            'data': raw_rows
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        subj2 = Subject.query.filter_by(name=name2).first()
        print(f"\nTest 2 - Import Subject:")
        print(f"  Name: {subj2.name}")
        print(f"  is_tle_specialization: {subj2.is_tle_specialization}")
        print(f"  Status: {subj2.data_status}")
        
        # Test 3
        name3 = f'{name2} EDITED'
        client.post('/admin/subjects', data={
            'id': subj2.id,
            'name': name3,
            'department': 'JHS',
            'duration_mins': '60',
            'meetings_per_week': '4',
            'grade_level': '9',
            'is_tle_specialization': '1'
        }, headers={'X-Requested-With': 'XMLHttpRequest'})
        
        db.session.refresh(subj2)
        print(f"\nTest 3 - Edit Subject:")
        print(f"  Name: {subj2.name}")
        print(f"  is_tle_specialization: {subj2.is_tle_specialization}")

        print("\n=== Verifying UI Display (Tests 1 & 2) ===")
        res_page = client.get('/admin/subjects')
        html = res_page.get_data(as_text=True)
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')
        
        row1 = soup.find('tr', {'data-name': name1})
        if row1:
            print(f"Row 1 (Add Form): data-status='{row1.get('data-status')}'")
            
        row3 = soup.find('tr', {'data-name': name3})
        if row3:
            print(f"Row 3 (Edited Imported): data-status='{row3.get('data-status')}'")
            badge = row3.find('span', string=lambda s: s and 'TLE System' in s)
            if badge:
                print("Row 3 (Edited Imported): 'TLE System' badge is PRESENT")
            else:
                print("Row 3 (Edited Imported): 'TLE System' badge is MISSING")

if __name__ == '__main__':
    test()
