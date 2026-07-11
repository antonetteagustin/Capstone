from app import app
from bs4 import BeautifulSoup

def test():
    with app.app_context(), app.test_client() as client:
        # Mock login
        with client.session_transaction() as sess:
            sess['_user_id'] = '1'
        
        res = client.get('/admin/subjects')
        html = res.get_data(as_text=True)
        soup = BeautifulSoup(html, 'html.parser')
        
        row = soup.find('tr', {'data-name': 'Incomplete Subject New'})
        if row:
            print(f"UI Status for 'Incomplete Subject New': {row.get('data-status')}")
            
        row_tle = soup.find('tr', {'data-name': 'Imported TLE Subj'})
        if row_tle:
            print(f"UI Status for 'Imported TLE Subj': {row_tle.get('data-status')}")
            badge = row_tle.find('span', string=lambda s: s and 'TLE System' in s)
            if badge:
                print("Found 'TLE System' badge for 'Imported TLE Subj'")
            else:
                print("Did NOT find 'TLE System' badge for 'Imported TLE Subj'")

if __name__ == '__main__':
    test()
