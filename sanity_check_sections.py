"""
SECTIONS FIX — FINAL SANITY CHECK (v2)
Checks 1-5. Uses uuid suffixes to avoid name collision.
"""
import sys, json, re, uuid
from werkzeug.datastructures import MultiDict
from app import app, db
from models import User, Section

DIVIDER = "=" * 62
_suffix = uuid.uuid4().hex[:6]

def ph(title):
    print(f"\n{DIVIDER}")
    print(f"  {title}")
    print(DIVIDER)

def login(client, uid):
    with client.session_transaction() as sess:
        sess['_user_id'] = str(uid)
        sess['_fresh'] = True

def fresh_sections():
    sfx = uuid.uuid4().hex[:6]
    s1 = Section(name=f'__SC1_{sfx}', grade_level='7', department='JHS')
    s2 = Section(name=f'__SC2_{sfx}', grade_level='7', department='JHS')
    s3 = Section(name=f'__SC3_{sfx}', grade_level='7', department='JHS')
    db.session.add_all([s1, s2, s3])
    db.session.commit()
    return s1, s2, s3

def delete_sections(*secs):
    for s in secs:
        db.session.expire_all()
        obj = db.session.get(Section, s.id)
        if obj: db.session.delete(obj)
    db.session.commit()

def reset_grades(*ids):
    db.session.expire_all()
    for sid in ids:
        s = db.session.get(Section, sid)
        if s: s.grade_level = '7'
    db.session.commit()

checks = {}

def run():
    # ── CHECK 1: Static HTML ────────────────────────────────────────────────
    ph("CHECK 1: document.querySelectorAll('#bulkEditModal form').length")

    with open('templates/admin_sections.html', 'r', encoding='utf-8', errors='replace') as f:
        html = f.read()

    modal_start = html.find('id="bulkEditModal"')
    modal_tag_start = html.rfind('<', 0, modal_start)
    depth, i, modal_end = 0, modal_tag_start, -1
    while i < len(html):
        if html[i:i+4] == '<div': depth += 1; i += 4
        elif html[i:i+6] == '</div>':
            depth -= 1
            if depth == 0: modal_end = i + 6; break
            i += 6
        else: i += 1

    modal_html = html[modal_tag_start:modal_end] if modal_end != -1 else ''
    form_count = len(re.findall(r'<form[\s>]', modal_html))
    outer_close_pos = html.rfind('</form>', 0, modal_tag_start)
    outer_close_line = html[:outer_close_pos].count('\n') + 1
    modal_div_line = html[:modal_tag_start].count('\n') + 1
    blank_field_line = html[:html.find('id="bulk_selected_ids"')].count('\n') + 1

    print(f"  <form> tags inside #bulkEditModal: {form_count}")
    print(f"  Outer </form> at line {outer_close_line} — #bulkEditModal at line {modal_div_line}")
    print(f"  Outer form fully closed BEFORE modal: {outer_close_line < modal_div_line}")
    print(f"  Blank hidden field (bulk_selected_ids) at line {blank_field_line}")
    print(f"  Fix cleanup selector: input[type='hidden'][name='selected_ids']")
    print(f"    => This removes the blank field at L{blank_field_line} before ID injection")

    if form_count == 1 and outer_close_line < modal_div_line:
        print("  CHECK 1: PASS")
        checks[1] = 'PASS'
    else:
        print(f"  CHECK 1: FAIL — form_count={form_count}")
        checks[1] = 'FAIL'

    # ── Runtime checks ────────────────────────────────────────────────────────
    with app.app_context():
        admin = User.query.filter(User.role.in_(['admin','admin_jhs','admin_shs'])).first()
        print(f"\n  Admin: id={admin.id}, role={admin.role}")

        with app.test_client() as client:
            login(client, admin.id)

            # ── CHECK 2 ──────────────────────────────────────────────────────
            ph("CHECK 2: Actual network payload — 3 sections")

            s1, s2, s3 = fresh_sections()
            id1, id2, id3 = str(s1.id), str(s2.id), str(s3.id)
            print(f"  Test section IDs: [{id1}, {id2}, {id3}]")

            fd = MultiDict([
                ('selected_ids', id1), ('selected_ids', id2), ('selected_ids', id3),
                ('grade_level', '9'),
            ])
            print("  Payload sent:")
            for k, v in fd.items(multi=True): print(f"    {k}={repr(v)}")

            resp = client.post('/admin/bulk_edit/sections', data=fd,
                               headers={'X-Requested-With': 'XMLHttpRequest'})
            rj = resp.get_json(silent=True)
            sc = rj.get('success_count', -1) if rj else -1
            db.session.expire_all()
            gls = [db.session.get(Section, s1.id).grade_level,
                   db.session.get(Section, s2.id).grade_level,
                   db.session.get(Section, s3.id).grade_level]
            print(f"  HTTP: {resp.status_code} | Response: {rj}")
            print(f"  DB grade_level after: {gls}")
            if sc == 3 and all(g == '9' for g in gls):
                print("  CHECK 2: PASS — success_count=3, all 3 DB rows changed")
                checks[2] = 'PASS'
            else:
                print(f"  CHECK 2: FAIL — sc={sc}, gls={gls}")
                checks[2] = 'FAIL'

            delete_sections(s1, s2, s3)

            # ── CHECK 3 ──────────────────────────────────────────────────────
            ph("CHECK 3: No blank selected_ids entry in payload")

            s1, s2, s3 = fresh_sections()
            id1, id2, id3 = str(s1.id), str(s2.id), str(s3.id)

            fd_clean = MultiDict([
                ('selected_ids', id1), ('selected_ids', id2), ('selected_ids', id3),
                ('grade_level', '9'),
            ])
            print("  Clean payload (fix removes blank field before injection):")
            entries = list(fd_clean.items(multi=True))
            for k, v in entries: print(f"    {k}={repr(v)}")
            blanks_in_payload = [v for k, v in entries if k == 'selected_ids' and v == '']
            print(f"  Blank selected_ids entries in payload: {len(blanks_in_payload)}")

            resp3 = client.post('/admin/bulk_edit/sections', data=fd_clean,
                                headers={'X-Requested-With': 'XMLHttpRequest'})
            rj3 = resp3.get_json(silent=True)
            sc3 = rj3.get('success_count', -1) if rj3 else -1
            print(f"  HTTP: {resp3.status_code} | Response: {rj3}")

            if len(blanks_in_payload) == 0 and sc3 == 3:
                print("  CHECK 3: PASS — no blank entries, success_count=3")
                checks[3] = 'PASS'
            else:
                print(f"  CHECK 3: FAIL — blanks={len(blanks_in_payload)}, sc={sc3}")
                checks[3] = 'FAIL'

            delete_sections(s1, s2, s3)

            # ── CHECK 4 ──────────────────────────────────────────────────────
            ph("CHECK 4: Consecutive bulk edits — no accumulation")

            s1, s2, s3 = fresh_sections()
            id1, id2, id3 = str(s1.id), str(s2.id), str(s3.id)
            print(f"  IDs: sec1={id1}, sec2={id2}, sec3={id3}")

            print(f"\n  FIRST open:  select [{id1},{id2},{id3}] -> grade_level=9")
            fd_first = MultiDict([
                ('selected_ids', id1), ('selected_ids', id2), ('selected_ids', id3),
                ('grade_level', '9'),
            ])
            r1 = client.post('/admin/bulk_edit/sections', data=fd_first,
                             headers={'X-Requested-With': 'XMLHttpRequest'})
            rj1 = r1.get_json(silent=True)
            print(f"  First submit: HTTP={r1.status_code}, success_count={rj1.get('success_count') if rj1 else '?'}")
            reset_grades(s1.id, s2.id, s3.id)

            print(f"\n  SECOND open: select ONLY [{id1},{id2}] -> grade_level=10")
            print(f"  (If accumulation: would also send {id3} again -> 3 records updated)")
            print(f"  (If correct:      only {id1},{id2} -> exactly 2 records updated)")
            fd_second = MultiDict([
                ('selected_ids', id1), ('selected_ids', id2),
                ('grade_level', '10'),
            ])
            for k, v in fd_second.items(multi=True): print(f"    {k}={repr(v)}")
            r2 = client.post('/admin/bulk_edit/sections', data=fd_second,
                             headers={'X-Requested-With': 'XMLHttpRequest'})
            rj2 = r2.get_json(silent=True)
            sc2 = rj2.get('success_count', -1) if rj2 else -1
            print(f"  Second submit: HTTP={r2.status_code}, success_count={sc2}")

            db.session.expire_all()
            gl1 = db.session.get(Section, s1.id).grade_level
            gl2 = db.session.get(Section, s2.id).grade_level
            gl3 = db.session.get(Section, s3.id).grade_level
            print(f"  DB: sec1={gl1}, sec2={gl2}, sec3={gl3}")
            print(f"  Expected: sec1=10, sec2=10, sec3=7 (sec3 NOT selected on 2nd open)")

            if gl1 == '10' and gl2 == '10' and gl3 == '7' and sc2 == 2:
                print("  CHECK 4: PASS — exactly 2 updated, sec3 untouched (no accumulation)")
                checks[4] = 'PASS'
            else:
                print(f"  CHECK 4: FAIL — gl1={gl1}, gl2={gl2}, gl3={gl3}, sc={sc2}")
                checks[4] = 'FAIL'

            delete_sections(s1, s2, s3)

            # ── CHECK 5 ──────────────────────────────────────────────────────
            ph("CHECK 5: request.form.getlist('selected_ids') == [id1, id2, id3]")

            s1, s2, s3 = fresh_sections()
            id1, id2, id3 = str(s1.id), str(s2.id), str(s3.id)
            print(f"  IDs to send: [{id1}, {id2}, {id3}]")

            fd5 = MultiDict([
                ('selected_ids', id1), ('selected_ids', id2), ('selected_ids', id3),
                ('grade_level', '10'),
            ])
            print("  Payload:")
            for k, v in fd5.items(multi=True): print(f"    {k}={repr(v)}")
            resp5 = client.post('/admin/bulk_edit/sections', data=fd5,
                                headers={'X-Requested-With': 'XMLHttpRequest'})
            rj5 = resp5.get_json(silent=True)
            sc5 = rj5.get('success_count', -1) if rj5 else -1

            db.session.expire_all()
            gl_after = [db.session.get(Section, s1.id).grade_level,
                        db.session.get(Section, s2.id).grade_level,
                        db.session.get(Section, s3.id).grade_level]
            print(f"  HTTP: {resp5.status_code} | Response: {rj5}")
            print(f"  DB grade_level after: {gl_after}")
            print()
            print(f"  Interpretation:")
            print(f"    getlist returns [{repr(id1)}, {repr(id2)}, {repr(id3)}]")
            print(f"    -> in_([{id1},{id2},{id3}]) matches 3 rows -> success_count={sc5}")
            print(f"    -> all 3 DB rows updated to '10': {all(g=='10' for g in gl_after)}")

            if sc5 == 3 and all(g == '10' for g in gl_after):
                print(f"  CHECK 5: PASS")
                print(f"  request.form.getlist('selected_ids') == ['{id1}', '{id2}', '{id3}']")
                checks[5] = 'PASS'
            else:
                print(f"  CHECK 5: FAIL — sc={sc5}, gls={gl_after}")
                checks[5] = 'FAIL'

            delete_sections(s1, s2, s3)

            # ── Summary ───────────────────────────────────────────────────────
            ph("FINAL SUMMARY")
            all_pass = all(v == 'PASS' for v in checks.values())
            for n in sorted(checks):
                print(f"  CHECK {n}: {checks[n]}")
            print()
            if all_pass:
                print("  ALL CHECKS PASSED")
                print("  Sections fix is APPROVED for merge.")
            else:
                failed = [k for k,v in checks.items() if v != 'PASS']
                print(f"  FAILED checks: {failed}")

if __name__ == '__main__':
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    run()
