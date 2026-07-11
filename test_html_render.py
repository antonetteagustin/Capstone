import json
from app import app, db
from models import Subject
from bs4 import BeautifulSoup
import re

def test():
    with app.app_context(), app.test_client() as client:
        with client.session_transaction() as sess:
            sess['_user_id'] = '1'
        
        # Make sure we have the subject
        subj = Subject.query.filter_by(is_tle_specialization=True).first()
        print(f"Testing with DB Subject: {subj.name}, TLE={subj.is_tle_specialization}")

        res = client.get('/admin/subjects')
        html = res.get_data(as_text=True)
        soup = BeautifulSoup(html, 'html.parser')

        row = soup.find('tr', {'data-name': subj.name})
        btn = row.find('button', class_='edit-subject-btn')
        print(f"Button raw HTML:\n{btn}")
        
        # Now let's extract the JS that handles openEditModal
        script = soup.find(string=re.compile('function openEditModal'))
        if script:
            m = re.search(r'function openEditModal\(data\).*?document\.getElementById\(\'edit_is_tle_specialization\'\)\.checked = ([^;]+);', script, re.DOTALL)
            if m:
                print("\nJS checks TLE using:", m.group(1))

if __name__ == '__main__':
    test()
