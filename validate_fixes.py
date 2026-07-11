"""
VALIDATION TESTS — Teachers and Sections Bulk Edit Fixes
Tests the ACTUAL backend endpoint behavior with correct payloads
(matching exactly what the fixed frontend will now send).
"""
import sys, json
from werkzeug.datastructures import MultiDict
from app import app, db
from models import User, Teacher, Section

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

            passed = 0
            failed = 0

            # ================================================================
            print("\n" + "="*60)
            print("TEACHERS — TEST CASE: Select 3, change max_hours_per_day")
            print("="*60)
            t1 = Teacher(name='__VT1', department='JHS', max_hours_per_day=4)
            t2 = Teacher(name='__VT2', department='JHS', max_hours_per_day=4)
            t3 = Teacher(name='__VT3', department='JHS', max_hours_per_day=4)
            db.session.add_all([t1, t2, t3])
            db.session.commit()
            print(f"Created: ids={[t1.id,t2.id,t3.id]}, max_hours_before=[4,4,4]")

            # Payload that the FIXED frontend now sends:
            # openBulkEditModal collects ids, form.reset(), re-checks same ids
            # confirmBulkEdit uses new FormData(form) -> picks up re-checked boxes
            fd = MultiDict([
                ('selected_ids', str(t1.id)),
                ('selected_ids', str(t2.id)),
                ('selected_ids', str(t3.id)),
                ('max_hours_per_day', '7'),
            ])
            print("PAYLOAD (what fixed frontend now sends):")
            for k,v in fd.items(multi=True): print(f"  {k}={repr(v)}")

            resp = client.post('/admin/bulk_edit/teachers', data=fd,
                               headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"HTTP: {resp.status_code}")
            loc = resp.headers.get('Location','')
            print(f"Redirect to: {loc}")

            db.session.expire_all()
            t1r = db.session.get(Teacher, t1.id)
            t2r = db.session.get(Teacher, t2.id)
            t3r = db.session.get(Teacher, t3.id)
            hours = [t1r.max_hours_per_day, t2r.max_hours_per_day, t3r.max_hours_per_day]
            changed = sum(1 for h in hours if h == 7)
            print(f"DB max_hours AFTER: {hours}")
            print(f"CHANGED: {changed} of 3")
            if changed == 3:
                print("RESULT: PASS — all 3 teachers updated")
                passed += 1
            else:
                print("RESULT: FAIL — not all 3 updated")
                failed += 1

            for t in [t1r, t2r, t3r]:
                if t: db.session.delete(t)
            db.session.commit()

            # ================================================================
            print("\n" + "="*60)
            print("TEACHERS — EDGE CASE: 0 selected (no selected_ids)")
            print("="*60)
            fd_empty = MultiDict([('max_hours_per_day', '7')])
            print("PAYLOAD:")
            for k,v in fd_empty.items(multi=True): print(f"  {k}={repr(v)}")
            resp_e = client.post('/admin/bulk_edit/teachers', data=fd_empty,
                                 headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"HTTP: {resp_e.status_code}")
            loc_e = resp_e.headers.get('Location','')
            print(f"Redirect to: {loc_e}")
            if resp_e.status_code == 302 and 'teachers' in loc_e:
                print("RESULT: PASS — empty selection correctly rejected (redirect)")
                passed += 1
            else:
                print("RESULT: FAIL — unexpected response")
                failed += 1

            # ================================================================
            print("\n" + "="*60)
            print("SECTIONS — TEST CASE: Select 3, change grade_level")
            print("="*60)
            sec1 = Section(name='__VS1', grade_level='7', department='JHS')
            sec2 = Section(name='__VS2', grade_level='7', department='JHS')
            sec3 = Section(name='__VS3', grade_level='7', department='JHS')
            db.session.add_all([sec1, sec2, sec3])
            db.session.commit()
            print(f"Created: ids={[sec1.id,sec2.id,sec3.id]}, grade_before=[7,7,7]")

            # Payload that the FIXED frontend now sends:
            # handleBulkEditClick injects individual hidden inputs into modal form
            # confirmBulkEdit serializes modal form -> correct multi-value selected_ids
            fd_sec = MultiDict([
                ('selected_ids', str(sec1.id)),
                ('selected_ids', str(sec2.id)),
                ('selected_ids', str(sec3.id)),
                ('grade_level', '8'),
            ])
            print("PAYLOAD (what fixed frontend now sends):")
            for k,v in fd_sec.items(multi=True): print(f"  {k}={repr(v)}")

            resp_sec = client.post('/admin/bulk_edit/sections', data=fd_sec,
                                   headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"HTTP: {resp_sec.status_code}")
            rj = resp_sec.get_json(silent=True)
            print(f"RESPONSE JSON: {rj}")

            db.session.expire_all()
            s1r = db.session.get(Section, sec1.id)
            s2r = db.session.get(Section, sec2.id)
            s3r = db.session.get(Section, sec3.id)
            gls = [s1r.grade_level, s2r.grade_level, s3r.grade_level]
            changed_sec = sum(1 for g in gls if g == '8')
            print(f"DB grade_level AFTER: {gls}")
            print(f"CHANGED: {changed_sec} of 3")
            sc = rj.get('success_count', 0) if rj else 0
            if changed_sec == 3 and sc == 3:
                print("RESULT: PASS — all 3 sections updated")
                passed += 1
            else:
                print("RESULT: FAIL — not all 3 updated")
                failed += 1

            for s in [s1r, s2r, s3r]:
                if s: db.session.delete(s)
            db.session.commit()

            # ================================================================
            print("\n" + "="*60)
            print("SECTIONS — EDGE CASE: comma-joined (old broken format)")
            print("  Confirms old format still fails (regression check)")
            print("="*60)
            sec1 = Section(name='__VS1', grade_level='7', department='JHS')
            sec2 = Section(name='__VS2', grade_level='7', department='JHS')
            sec3 = Section(name='__VS3', grade_level='7', department='JHS')
            db.session.add_all([sec1, sec2, sec3])
            db.session.commit()
            fd_old = MultiDict([
                ('selected_ids', f'{sec1.id},{sec2.id},{sec3.id}'),
                ('grade_level', '8'),
            ])
            print("PAYLOAD:")
            for k,v in fd_old.items(multi=True): print(f"  {k}={repr(v)}")
            resp_old = client.post('/admin/bulk_edit/sections', data=fd_old,
                                   headers={'X-Requested-With':'XMLHttpRequest'})
            rj_old = resp_old.get_json(silent=True)
            sc_old = rj_old.get('success_count', 0) if rj_old else -1
            print(f"HTTP: {resp_old.status_code}, success_count={sc_old}")
            if sc_old == 0:
                print("RESULT: PASS (confirmed: old comma-join format still yields 0 updates as expected)")
                passed += 1
            else:
                print("RESULT: UNEXPECTED — old format somehow updated records")
                failed += 1
            db.session.expire_all()
            for s in [db.session.get(Section,sec1.id), db.session.get(Section,sec2.id), db.session.get(Section,sec3.id)]:
                if s: db.session.delete(s)
            db.session.commit()

            # ================================================================
            print("\n" + "="*60)
            print(f"VALIDATION SUMMARY: {passed} passed, {failed} failed")
            if failed == 0:
                print("ALL TESTS PASSED")
            else:
                print("SOME TESTS FAILED")

if __name__ == '__main__':
    run()
