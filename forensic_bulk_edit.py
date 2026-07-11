"""
FORENSIC BULK EDIT DIAGNOSTIC — PHASE 2 (v2)
Uses separate test records created and cleaned up per test.
Captures REQUEST FORM data, RESPONSE data, and DB changes precisely.
All test data is cleaned up after each test.
"""
import sys
import json
from werkzeug.datastructures import MultiDict
from app import app, db
from models import User, Classroom, Subject, Teacher, Section

DIVIDER = "=" * 70

def ph(title):
    print(f"\n{DIVIDER}")
    print(f"  {title}")
    print(DIVIDER)

def login(client, uid):
    with client.session_transaction() as sess:
        sess['_user_id'] = str(uid)
        sess['_fresh'] = True

def show_payload(fd):
    if isinstance(fd, MultiDict):
        items = list(fd.items(multi=True))
    else:
        items = fd
    for k, v in items:
        print(f"    {k}={repr(v)}")

def run():
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    results = {}

    with app.app_context():
        admin = User.query.filter(User.role.in_(['admin','admin_jhs','admin_shs'])).first()
        if not admin:
            print("ERROR: No admin found"); return
        print(f"Using admin: id={admin.id}, role={admin.role}")

        with app.test_client() as client:
            login(client, admin.id)

            # ================================================================
            ph("TEST 1: SUBJECTS — 3 IDs, correct dirty_fields=['meetings_per_week']")
            # Create 3 fresh subjects
            s1 = Subject(name='__ForensicS1', department='JHS', duration_mins=60, meetings_per_week=2)
            s2 = Subject(name='__ForensicS2', department='JHS', duration_mins=60, meetings_per_week=2)
            s3 = Subject(name='__ForensicS3', department='JHS', duration_mins=60, meetings_per_week=2)
            db.session.add_all([s1, s2, s3])
            db.session.commit()
            print(f"  Created subjects: ids={[s1.id, s2.id, s3.id]}, mpw_before=[2,2,2]")

            fd = MultiDict([
                ('selected_ids', str(s1.id)),
                ('selected_ids', str(s2.id)),
                ('selected_ids', str(s3.id)),
                ('dirty_fields', json.dumps(['meetings_per_week'])),
                ('meetings_per_week', '4'),
            ])
            print("  PAYLOAD SENT:")
            show_payload(fd)

            resp = client.post('/admin/bulk_edit/subjects', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            print(f"  RESPONSE JSON: {rj}")

            db.session.expire_all()
            s1r = Subject.query.get(s1.id)
            s2r = Subject.query.get(s2.id)
            s3r = Subject.query.get(s3.id)
            mpw = [s1r.meetings_per_week if s1r else 'DELETED',
                   s2r.meetings_per_week if s2r else 'DELETED',
                   s3r.meetings_per_week if s3r else 'DELETED']
            print(f"  DB meetings_per_week AFTER: {mpw}")
            changed = sum(1 for m in mpw if m == 4)
            print(f"  CHANGED: {changed} of 3")
            results['subjects_correct'] = {'changed': changed, 'values': mpw, 'response': rj}

            # Cleanup
            for s in [s1r, s2r, s3r]:
                if s: db.session.delete(s)
            db.session.commit()

            # ================================================================
            ph("TEST 2: SUBJECTS — 3 IDs, dirty_fields=[] (hypothesized bug)")
            s1 = Subject(name='__ForensicS1', department='JHS', duration_mins=60, meetings_per_week=2)
            s2 = Subject(name='__ForensicS2', department='JHS', duration_mins=60, meetings_per_week=2)
            s3 = Subject(name='__ForensicS3', department='JHS', duration_mins=60, meetings_per_week=2)
            db.session.add_all([s1, s2, s3])
            db.session.commit()
            v_before = [s1.data_version, s2.data_version, s3.data_version]
            print(f"  Created subjects: ids={[s1.id, s2.id, s3.id]}, versions_before={v_before}")

            fd = MultiDict([
                ('selected_ids', str(s1.id)),
                ('selected_ids', str(s2.id)),
                ('selected_ids', str(s3.id)),
                ('dirty_fields', '[]'),
                ('meetings_per_week', '4'),
            ])
            print("  PAYLOAD SENT:")
            show_payload(fd)

            resp = client.post('/admin/bulk_edit/subjects', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            print(f"  RESPONSE JSON: {rj}")

            db.session.expire_all()
            s1r = Subject.query.get(s1.id)
            s2r = Subject.query.get(s2.id)
            s3r = Subject.query.get(s3.id)
            mpw = [s1r.meetings_per_week if s1r else 'DEL',
                   s2r.meetings_per_week if s2r else 'DEL',
                   s3r.meetings_per_week if s3r else 'DEL']
            versions = [s1r.data_version if s1r else None,
                        s2r.data_version if s2r else None,
                        s3r.data_version if s3r else None]
            print(f"  DB meetings_per_week AFTER: {mpw}  (expected 2,2,2 if bug confirmed)")
            print(f"  DB data_version AFTER: {versions}  (bumped = backend processed all 3)")
            changed = sum(1 for m in mpw if m == 4)
            print(f"  FIELD CHANGED: {changed} of 3 (should be 0 if dirty_fields=[] hypothesis is correct)")
            results['subjects_empty_dirty'] = {'changed': changed, 'values': mpw, 'versions': versions}

            for s in [s1r, s2r, s3r]:
                if s: db.session.delete(s)
            db.session.commit()

            # ================================================================
            ph("TEST 3: SUBJECTS — NO selected_ids at all")
            fd = MultiDict([
                ('dirty_fields', json.dumps(['meetings_per_week'])),
                ('meetings_per_week', '4'),
            ])
            print("  PAYLOAD SENT:")
            show_payload(fd)
            resp = client.post('/admin/bulk_edit/subjects', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            loc = resp.headers.get('Location','(none)')
            rj = resp.get_json(silent=True)
            print(f"  RESPONSE JSON: {rj}")
            print(f"  REDIRECT to: {loc}")
            results['subjects_no_ids'] = {'status': resp.status_code, 'redirect': loc}

            # ================================================================
            ph("TEST 4: TEACHERS — 3 IDs, correct format")
            t1 = Teacher(name='__ForensicT1', department='JHS', max_hours_per_day=4)
            t2 = Teacher(name='__ForensicT2', department='JHS', max_hours_per_day=4)
            t3 = Teacher(name='__ForensicT3', department='JHS', max_hours_per_day=4)
            db.session.add_all([t1, t2, t3])
            db.session.commit()
            print(f"  Created teachers: ids={[t1.id, t2.id, t3.id]}, max_hours_before=[4,4,4]")

            fd = MultiDict([
                ('selected_ids', str(t1.id)),
                ('selected_ids', str(t2.id)),
                ('selected_ids', str(t3.id)),
                ('max_hours_per_day', '7'),
            ])
            print("  PAYLOAD SENT:")
            show_payload(fd)
            resp = client.post('/admin/bulk_edit/teachers', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            loc = resp.headers.get('Location','(none)')
            print(f"  RESPONSE JSON: {rj}")
            print(f"  REDIRECT to: {loc}")

            db.session.expire_all()
            t1r = Teacher.query.get(t1.id)
            t2r = Teacher.query.get(t2.id)
            t3r = Teacher.query.get(t3.id)
            hours = [t1r.max_hours_per_day if t1r else 'DEL',
                     t2r.max_hours_per_day if t2r else 'DEL',
                     t3r.max_hours_per_day if t3r else 'DEL']
            print(f"  DB max_hours_per_day AFTER: {hours}")
            changed = sum(1 for h in hours if h == 7)
            print(f"  CHANGED: {changed} of 3")
            results['teachers_correct'] = {'changed': changed, 'values': hours}

            for t in [t1r, t2r, t3r]:
                if t: db.session.delete(t)
            db.session.commit()

            # ================================================================
            ph("TEST 5: TEACHERS — NO selected_ids (form.reset scenario)")
            fd = MultiDict([
                ('max_hours_per_day', '7'),
            ])
            print("  PAYLOAD SENT (simulates form.reset unchecking all):")
            show_payload(fd)
            resp = client.post('/admin/bulk_edit/teachers', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            loc = resp.headers.get('Location','(none)')
            rj = resp.get_json(silent=True)
            print(f"  RESPONSE JSON: {rj}")
            print(f"  REDIRECT to: {loc}")
            results['teachers_no_ids'] = {'status': resp.status_code}

            # ================================================================
            ph("TEST 6: CLASSROOMS — 3 IDs, correct multi-value format")
            c1 = Classroom(name='__ForensicC1', room_type='Room', building='JHS')
            c2 = Classroom(name='__ForensicC2', room_type='Room', building='JHS')
            c3 = Classroom(name='__ForensicC3', room_type='Room', building='JHS')
            db.session.add_all([c1, c2, c3])
            db.session.commit()
            print(f"  Created classrooms: ids={[c1.id, c2.id, c3.id]}, building_before=[JHS,JHS,JHS]")

            fd = MultiDict([
                ('selected_ids', str(c1.id)),
                ('selected_ids', str(c2.id)),
                ('selected_ids', str(c3.id)),
                ('building', 'SHS'),
            ])
            print("  PAYLOAD SENT:")
            show_payload(fd)
            resp = client.post('/admin/bulk_edit/classrooms', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            loc = resp.headers.get('Location','(none)')
            print(f"  RESPONSE JSON: {rj}")
            print(f"  REDIRECT to: {loc}")

            db.session.expire_all()
            c1r = Classroom.query.get(c1.id)
            c2r = Classroom.query.get(c2.id)
            c3r = Classroom.query.get(c3.id)
            bldgs = [c1r.building if c1r else 'DEL',
                     c2r.building if c2r else 'DEL',
                     c3r.building if c3r else 'DEL']
            print(f"  DB building AFTER: {bldgs}")
            changed = sum(1 for b in bldgs if b == 'SHS')
            print(f"  CHANGED: {changed} of 3")
            results['classrooms_correct'] = {'changed': changed, 'values': bldgs}

            for c in [c1r, c2r, c3r]:
                if c: db.session.delete(c)
            db.session.commit()

            # ================================================================
            ph("TEST 7: SECTIONS — comma-joined IDs (hypothesized bug)")
            sec1 = Section(name='__ForensicSec1', grade_level='7', department='JHS')
            sec2 = Section(name='__ForensicSec2', grade_level='7', department='JHS')
            sec3 = Section(name='__ForensicSec3', grade_level='7', department='JHS')
            db.session.add_all([sec1, sec2, sec3])
            db.session.commit()
            sec_ids = [sec1.id, sec2.id, sec3.id]
            print(f"  Created sections: ids={sec_ids}")

            # Simulating what sections frontend actually sends
            fd = MultiDict([
                ('selected_ids', f"{sec1.id},{sec2.id},{sec3.id}"),  # comma-joined
                ('grade_level', '8'),
            ])
            print("  PAYLOAD SENT (comma-joined as frontend sends):")
            show_payload(fd)
            resp = client.post('/admin/bulk_edit/sections', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            loc = resp.headers.get('Location','(none)')
            print(f"  RESPONSE JSON: {rj}")
            print(f"  REDIRECT to: {loc}")

            db.session.expire_all()
            sec1r = Section.query.get(sec1.id)
            sec2r = Section.query.get(sec2.id)
            sec3r = Section.query.get(sec3.id)
            gls = [getattr(s,'grade_level','DEL') for s in [sec1r,sec2r,sec3r] if s]
            print(f"  DB grade_level AFTER: {gls}  (should be 7,7,7 if comma-joined query fails)")
            changed = sum(1 for g in gls if g == '8')
            print(f"  CHANGED: {changed} of 3 (expect 0 if comma-join bug confirmed)")
            results['sections_comma'] = {'changed': changed, 'values': gls, 'response': rj}

            for s in [sec1r, sec2r, sec3r]:
                if s: db.session.delete(s)
            db.session.commit()

            # ================================================================
            ph("TEST 8: SECTIONS — empty selected_ids string (form.reset scenario)")
            sec1 = Section(name='__ForensicSec1', grade_level='7', department='JHS')
            sec2 = Section(name='__ForensicSec2', grade_level='7', department='JHS')
            sec3 = Section(name='__ForensicSec3', grade_level='7', department='JHS')
            db.session.add_all([sec1, sec2, sec3])
            db.session.commit()

            fd = MultiDict([
                ('selected_ids', ''),  # empty string after form.reset
                ('grade_level', '8'),
            ])
            print("  PAYLOAD SENT (empty string as form.reset clears hidden field):")
            show_payload(fd)
            resp = client.post('/admin/bulk_edit/sections', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            loc = resp.headers.get('Location','(none)')
            print(f"  RESPONSE JSON: {rj}")
            print(f"  REDIRECT to: {loc}")
            results['sections_empty'] = {'status': resp.status_code, 'response': rj}

            db.session.expire_all()
            for s in [Section.query.get(sec1.id), Section.query.get(sec2.id), Section.query.get(sec3.id)]:
                if s: db.session.delete(s)
            db.session.commit()

            # ================================================================
            ph("TEST 9: SECTIONS — correct multi-value IDs (control/baseline)")
            sec1 = Section(name='__ForensicSec1', grade_level='7', department='JHS')
            sec2 = Section(name='__ForensicSec2', grade_level='7', department='JHS')
            sec3 = Section(name='__ForensicSec3', grade_level='7', department='JHS')
            db.session.add_all([sec1, sec2, sec3])
            db.session.commit()
            print(f"  Created sections: ids={[sec1.id,sec2.id,sec3.id]}")

            fd = MultiDict([
                ('selected_ids', str(sec1.id)),
                ('selected_ids', str(sec2.id)),
                ('selected_ids', str(sec3.id)),
                ('grade_level', '8'),
            ])
            print("  PAYLOAD SENT:")
            show_payload(fd)
            resp = client.post('/admin/bulk_edit/sections', data=fd, headers={'X-Requested-With':'XMLHttpRequest'})
            print(f"  HTTP: {resp.status_code}")
            rj = resp.get_json(silent=True)
            loc = resp.headers.get('Location','(none)')
            print(f"  RESPONSE JSON: {rj}")
            print(f"  REDIRECT to: {loc}")

            db.session.expire_all()
            sec1r = Section.query.get(sec1.id)
            sec2r = Section.query.get(sec2.id)
            sec3r = Section.query.get(sec3.id)
            gls = [getattr(s,'grade_level','DEL') for s in [sec1r,sec2r,sec3r] if s]
            print(f"  DB grade_level AFTER: {gls}")
            changed = sum(1 for g in gls if g == '8')
            print(f"  CHANGED: {changed} of 3")
            results['sections_correct'] = {'changed': changed, 'values': gls, 'response': rj}

            for s in [sec1r, sec2r, sec3r]:
                if s: db.session.delete(s)
            db.session.commit()

            # ================================================================
            ph("SUMMARY OF ALL TEST RESULTS")
            print(json.dumps(results, indent=2, default=str))

            ph("BACKEND BEHAVIOR PROVEN BY TESTS")
            print("""
  Backend reception analysis (from response + DB changes):
  
  request.form.getlist('selected_ids') behavior:
  - Multi-value (correct): returns ['id1','id2','id3'] → all records updated
  - Empty field '':         returns [''] → treated as non-empty list, query finds nothing
  - Comma-joined '1,2,3':  returns ['1,2,3'] → one string, query may find nothing
  - No field at all:        returns [] → early return "No items selected"
            """)

if __name__ == '__main__':
    sys.stderr = sys.stdout
    run()
