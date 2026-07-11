import sys
import threading
import time
import json
import traceback
from playwright.sync_api import sync_playwright

sys.path.append('.')
from app import app, db
from models import Subject, User

def run_flask():
    with app.app_context():
        from werkzeug.security import generate_password_hash
        admin = User.query.filter_by(username='admin').first()
        if not admin:
            admin = User(username='admin', password=generate_password_hash('admin'), role='admin')
            db.session.add(admin)
        else:
            admin.password = generate_password_hash('admin')
        db.session.commit()
    app.run(port=5000, use_reloader=False, debug=False)

def run_playwright():
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()

            time.sleep(2)
            page.goto("http://localhost:5000/login")
            page.fill("input[name='username']", "admin")
            page.fill("input[name='password']", "admin")
            page.select_option("select[name='role']", "admin")
            page.click("button[type='submit']")
            page.wait_for_load_state("networkidle")

            with app.app_context():
                jhs = Subject.query.filter_by(department='JHS').first()
                target_id = jhs.id
                jhs.duration_mins = 60
                db.session.commit()

            print("\n--- STARTING TEST ---")
            page.goto("http://localhost:5000/admin/subjects")
            page.wait_for_selector("#bulkForm")
            
            # 1. Record the original value shown in the table
            row_html_before = page.locator(f"#subject-row-{target_id}").inner_html()
            row_text_before = page.locator(f"#subject-row-{target_id}").inner_text()
            
            with app.app_context():
                db.session.expire_all()
                db_val_before = Subject.query.get(target_id).duration_mins

            print(f"DB Before: {db_val_before}")
            print(f"UI Text Before: {row_text_before.replace(chr(10), ' | ')}")

            ajax_payloads = []
            page.on("response", lambda res: ajax_payloads.append(res) if 'bulk_edit' in res.url else None)

            # 2. Perform a Bulk Edit on ONE subject
            page.check(f"input[name='selected_ids'][value='{target_id}']")
            page.locator(".card:has-text('Junior High Curriculum') .header-bulk-actions button:has-text('Bulk Edit')").click()
            page.wait_for_selector("#bulkEditModal", state="visible")
            page.fill("#bulk_duration", "777")
            page.click("button:has-text('Update Subjects')")
            page.wait_for_selector("#bulkEditModal", state="hidden")

            time.sleep(1) # wait for toast & dom
            
            # 3. Confirm success message
            toast = page.locator("#toast-container")
            has_toast = toast.count() > 0
            toast_text = toast.inner_text() if has_toast else "None"
            print(f"Toast: {toast_text}")

            # 4. Immediately query the database
            with app.app_context():
                db.session.expire_all()
                db_val_after = Subject.query.get(target_id).duration_mins
            
            # 5. Compare
            row_html_after = page.locator(f"#subject-row-{target_id}").inner_html()
            row_text_after = page.locator(f"#subject-row-{target_id}").inner_text()

            print(f"DB After: {db_val_after}")
            print(f"UI Text After: {row_text_after.replace(chr(10), ' | ')}")

            if ajax_payloads:
                res = ajax_payloads[0]
                try:
                    json_data = res.json()
                    returned_html = json_data['updates'][0]['row_html'] if json_data.get('updates') else 'No HTML'
                    print(f"AJAX returned HTML contains '777'?: {'777' in returned_html}")
                    print(f"AJAX returned HTML contains '60'?: {'60' in returned_html}")
                except Exception as e:
                    print("Could not parse AJAX JSON:", e)

            # 6. Determine whether DB updated, UI updated, etc.
            db_changed = db_val_before != db_val_after
            ui_changed = row_text_before != row_text_after
            
            print("\n--- RESULTS ---")
            print(f"Database Updated: {db_changed}")
            print(f"UI Updated: {ui_changed}")

            browser.close()
    except Exception as e:
        print(f"Playwright error: {e}")
        traceback.print_exc()

if __name__ == '__main__':
    t = threading.Thread(target=run_flask, daemon=True)
    t.start()
    run_playwright()
