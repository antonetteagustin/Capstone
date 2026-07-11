"""
SUBJECTS — FINAL FORENSIC VERIFICATION ONLY
Tests three scenarios:
  A) 3 subjects, correct dirty_fields — do all 3 update?
  B) 3 subjects, dirty_fields=[] — do any update?
  C) 3 subjects, dirty_fields missing — do any update?
No code changes made.
"""
import sys, json
from werkzeug.datastructures import MultiDict
from app import app, db
from models import User, Subject

def run():
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    with app.app_context():
        admin = User.query.filter(User.role.in_(['admin','admin_jhs','admin_shs'])).first()
        print(f"Admin: id={admin.id}, role={admin.role}")

        with app.test_client() as client:
            with client.session_transaction() as sess:
                sess['_user_id'] = str(admin.id)
                sess['_fresh'] = True

            # ── Create 3 test subjects ──────────────────────────────────────
            s1 = Subject(name='__FVS1', department='JHS', duration_mins=60, meetings_per_week=2)
            s2 = Subject(name='__FVS2', department='JHS', duration_mins=60, meetings_per_week=2)
            s3 = Subject(name='__FVS3', department='JHS', duration_mins=60, meetings_per_week=2)
            db.session.add_all([s1, s2, s3])
            db.session.commit()
            ids = [str(s1.id), str(s2.id), str(s3.id)]
            print(f"\nTest subjects created: {ids}, mpw_before=[2,2,2]")

            # ── SCENARIO A: Correct dirty_fields ───────────────────────────
            print("\n" + "="*60)
            print("SCENARIO A: dirty_fields=['meetings_per_week'], target=4")
            fd = MultiDict([
                ('selected_ids', ids[0]),('selected_ids', ids[1]),('selected_ids', ids[2]),
                ('dirty_fields', json.dumps(['meetings_per_week'])),
                ('meetings_per_week', '4'),
            ])
            print("PAYLOAD:")
            for k,v in fd.items(multi=True): print(f"  {k}={repr(v)}")
            resp = client.post('/admin/bulk_edit/subjects', data=fd,
                               headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            print(f"RESPONSE: {rj}")
            db.session.expire_all()
            vals_a = [Subject.query.get(int(i)).meetings_per_week for i in ids]
            changed_a = sum(1 for v in vals_a if v == 4)
            print(f"DB mpw AFTER: {vals_a}")
            print(f"CHANGED: {changed_a} of 3  --> {'A) all 3' if changed_a==3 else 'B) exactly 1' if changed_a==1 else 'C) none'}")

            # Reset for next test
            for i in ids:
                s = Subject.query.get(int(i))
                s.meetings_per_week = 2
            db.session.commit()

            # ── SCENARIO B: dirty_fields=[] (what frontend actually sends) ──
            print("\n" + "="*60)
            print("SCENARIO B: dirty_fields=[] (browser sends when no field changed in modal)")
            fd2 = MultiDict([
                ('selected_ids', ids[0]),('selected_ids', ids[1]),('selected_ids', ids[2]),
                ('dirty_fields', '[]'),
                ('meetings_per_week', '4'),
            ])
            print("PAYLOAD:")
            for k,v in fd2.items(multi=True): print(f"  {k}={repr(v)}")
            resp2 = client.post('/admin/bulk_edit/subjects', data=fd2,
                                headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"HTTP: {resp2.status_code}")
            rj2 = resp2.get_json(silent=True)
            print(f"RESPONSE: {rj2}")
            db.session.expire_all()
            vals_b = [Subject.query.get(int(i)).meetings_per_week for i in ids]
            changed_b = sum(1 for v in vals_b if v == 4)
            versions_b = [Subject.query.get(int(i)).data_version for i in ids]
            print(f"DB mpw AFTER: {vals_b}")
            print(f"DB data_version AFTER: {versions_b}  (bumped = backend ran for each)")
            print(f"CHANGED: {changed_b} of 3  --> {'A) all 3' if changed_b==3 else 'B) exactly 1' if changed_b==1 else 'C) none'}")

            # Reset
            for i in ids:
                s = Subject.query.get(int(i))
                s.meetings_per_week = 2
            db.session.commit()

            # ── SCENARIO C: dirty_fields missing entirely ──────────────────
            print("\n" + "="*60)
            print("SCENARIO C: dirty_fields key missing (not sent at all)")
            fd3 = MultiDict([
                ('selected_ids', ids[0]),('selected_ids', ids[1]),('selected_ids', ids[2]),
                ('meetings_per_week', '4'),
            ])
            print("PAYLOAD:")
            for k,v in fd3.items(multi=True): print(f"  {k}={repr(v)}")
            resp3 = client.post('/admin/bulk_edit/subjects', data=fd3,
                                headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"HTTP: {resp3.status_code}")
            rj3 = resp3.get_json(silent=True)
            print(f"RESPONSE: {rj3}")
            db.session.expire_all()
            vals_c = [Subject.query.get(int(i)).meetings_per_week for i in ids]
            changed_c = sum(1 for v in vals_c if v == 4)
            print(f"DB mpw AFTER: {vals_c}")
            print(f"CHANGED: {changed_c} of 3  --> {'A) all 3' if changed_c==3 else 'B) exactly 1' if changed_c==1 else 'C) none'}")

            # ── Cleanup ───────────────────────────────────────────────────
            for i in ids:
                s = Subject.query.get(int(i))
                if s: db.session.delete(s)
            db.session.commit()
            print("\nCleanup complete. No permanent changes.")

if __name__ == '__main__':
    run()
