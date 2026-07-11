"""
TLE FC Root Cause Verification - J35 / Grade 10
------------------------------------------------
Runs inside Flask app context. Queries DB, builds exact t_busy maps
from the active schedule run, then performs all four required checks:

  1. Teacher availability (weekly + per-day)
  2. Cross-day feasibility
  3. Slot fragmentation detection
  4. FC decision trace (mirrors _forward_check logic)

Outputs a single final classification:
  GREEN  TEACHER SHORTAGE      -- all teachers fail on ALL days
  YELLOW SLOT CONFLICT/FRAG   -- teachers exist but no valid time window
  RED    HYBRID                -- partial shortage + fragmentation mix
"""

import sys
import io
# Force UTF-8 output so box-drawing chars don't crash cp1252 terminals
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.append('.')
from app import app
from models import Teacher, Subject, Section, Schedule, ScheduleRun, Setting, Classroom

# ─── helpers ────────────────────────────────────────────────────────────────

def t2m(t_str):
    h, m = map(int, t_str.split(':'))
    return h * 60 + m

def m2t(m):
    return f"{m//60:02d}:{m%60:02d}"

SEP = '-' * 70

def hdr(title):
    print(f"\n{SEP}")
    print(f"  {title}")
    print(SEP)

# ─── main ───────────────────────────────────────────────────────────────────

def run():
    with app.app_context():

        # ── 0. Configuration ─────────────────────────────────────────────
        settings = {s.key: s.value for s in Setting.query.all()}
        days = settings.get('active_days',
                            'Monday,Tuesday,Wednesday,Thursday,Friday').split(',')
        days = [d.strip() for d in days if d.strip()]

        TARGET_SECTION  = 'J35'
        TARGET_GRADE    = '10'
        TARGET_SUBJECT  = 'TLE'

        # Grade 10 JHS shift — check AM/PM from settings
        is_pm = settings.get('jhs_pm_grade_10') in ['active', 'on']
        if is_pm:
            SHIFT_START = t2m(settings.get('jhs_pm_start', '12:00'))
            SHIFT_END   = t2m(settings.get('jhs_pm_end',   '18:00'))
            BREAK       = (t2m(settings.get('jhs_pm_break_start', '15:00')),
                          t2m(settings.get('jhs_pm_break_end',   '15:30')))
        else:
            SHIFT_START = t2m(settings.get('jhs_am_start', '06:00'))
            SHIFT_END   = t2m(settings.get('jhs_am_end',   '12:00'))
            BREAK       = (t2m(settings.get('jhs_am_break_start', '09:00')),
                          t2m(settings.get('jhs_am_break_end',   '09:30')))

        SHIFT_LABEL = 'PM' if is_pm else 'AM'
        BREAKS      = [BREAK]
        net_shift_mins = (SHIFT_END - SHIFT_START) - (BREAK[1] - BREAK[0])

        print(f"\n{'='*70}")
        print(f"  TLE FC ROOT CAUSE DIAGNOSTIC -- {TARGET_SECTION} / Grade {TARGET_GRADE}")
        print(f"{'='*70}")
        print(f"  Shift : {SHIFT_LABEL}  {m2t(SHIFT_START)}-{m2t(SHIFT_END)}")
        print(f"  Break : {m2t(BREAK[0])}-{m2t(BREAK[1])}")
        print(f"  Net   : {net_shift_mins} min/day")
        print(f"  Days  : {', '.join(days)}")

        # ── 1. Locate Subject & Section ──────────────────────────────────
        hdr("1. Subject & Section Lookup")

        tle_sub = Subject.query.filter(
            Subject.name.ilike(TARGET_SUBJECT),
            Subject.department == 'JHS'
        ).first()

        if not tle_sub:
            print(f"  [FAIL] Subject '{TARGET_SUBJECT}' not found in JHS.")
            return

        section = Section.query.filter_by(name=TARGET_SECTION).first()
        if not section:
            print(f"  [FAIL] Section '{TARGET_SECTION}' not found.")
            return

        print(f"  Subject : {tle_sub.name}  (ID={tle_sub.id})")
        print(f"  Duration: {tle_sub.duration_mins} min")
        print(f"  Freq    : {tle_sub.meetings_per_week}x/week")
        print(f"  Section : {section.name}  Grade={section.grade_level}  Dept={section.department}")

        TLE_DUR = tle_sub.duration_mins

        # ── 2. Find Eligible TLE Teachers ───────────────────────────────
        hdr("2. Eligible TLE Teacher Pool for Grade 10")

        all_teachers = Teacher.query.filter_by(is_active=True).all()

        def gl_match(req, target_str):
            if not target_str: return True
            def norm(g): return str(g).strip().upper().replace('GRADE','').strip()
            r = norm(req)
            if not r: return True
            targets = [norm(g) for g in str(target_str).split(',') if norm(g)]
            if 'ALL JHS' in str(target_str).upper() and r in ['7','8','9','10']: return True
            return any(r == t or (len(r) >= 1 and r in t) for t in targets)

        eligible = []
        for t in all_teachers:
            if t.name.lower() == 'tba': continue
            sub_list = [s.strip() for s in (t.subjects or '').split(',')]
            if TARGET_SUBJECT not in sub_list: continue
            if not gl_match(TARGET_GRADE, t.grade_levels): continue
            if t.department not in ('JHS', 'Both'): continue
            eligible.append(t)

        if not eligible:
            print(f"  [FAIL] NO eligible teachers found for TLE / Grade {TARGET_GRADE}.")
            print("  --> CONFIRMED: TRUE TEACHER SHORTAGE (no teachers configured)")
            return

        print(f"  Found {len(eligible)} eligible teacher(s):")
        for t in eligible:
            print(f"    - {t.name}  (ID={t.id}  max_day={t.max_hours_per_day}h  "
                  f"stay={t.stay_window_hours}h  dept={t.department}  "
                  f"grades={t.grade_levels})")

        # ── 3. Build t_busy from Active Run ─────────────────────────────
        hdr("3. Busy Maps from Active Schedule Run")

        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if not active_run:
            print("  [FAIL] No active schedule run found. Cannot build busy maps.")
            return

        print(f"  Active run ID: {active_run.id}  created: {active_run.created_at}")

        all_scheds = Schedule.query.filter_by(run_id=active_run.id).all()

        t_busy = {t.id: {d: set() for d in days} for t in eligible}
        t_weekly_scheduled = {t.id: 0 for t in eligible}

        for sch in all_scheds:
            if sch.teacher_id not in t_busy: continue
            if sch.day_of_week not in days: continue
            s_m = t2m(sch.start_time)
            e_m = t2m(sch.end_time)
            t_busy[sch.teacher_id][sch.day_of_week].update(range(s_m, e_m, 5))
            t_weekly_scheduled[sch.teacher_id] += (e_m - s_m)

        # ── 4. Teacher Availability Check ───────────────────────────────
        hdr("4. Teacher Availability Check (Weekly + Daily)")

        daily_max = {t.id: t.max_hours_per_day for t in eligible}

        print(f"\n  {'Teacher':<20} {'Sched/wk':>10} {'Cap/wk':>10} {'Rem/wk':>10}  Exhausted?")
        print(f"  {'-'*20} {'-'*10} {'-'*10} {'-'*10}  {'-'*10}")

        teacher_weekly_exhausted = {}
        for t in eligible:
            sched   = t_weekly_scheduled[t.id]
            cap_wk  = t.max_hours_per_day * len(days)
            remain  = cap_wk - sched
            exh     = (remain < TLE_DUR)
            teacher_weekly_exhausted[t.id] = exh
            flag    = "YES [X]" if exh else "no  [ok]"
            print(f"  {t.name:<20} {sched:>8}m  {cap_wk:>8}m  {remain:>8}m    {flag}")

        all_weekly_exhausted = all(teacher_weekly_exhausted.values())
        any_weekly_exhausted = any(teacher_weekly_exhausted.values())

        print(f"\n  Daily remaining free minutes (cap - used):")
        print(f"  {'Teacher':<20}", end='')
        for d in days:
            print(f"  {d[:3]:>8}", end='')
        print(f"  {'Valid days':>10}")
        print(f"  {'-'*20}", end='')
        for _ in days: print(f"  {'-'*8}", end='')
        print(f"  {'-'*10}")

        teacher_viable_days = {}
        for t in eligible:
            viable_days_t = []
            print(f"  {t.name:<20}", end='')
            for d in days:
                used   = len(t_busy[t.id][d]) * 5
                remain = daily_max[t.id] - used
                mark   = 'v' if remain >= TLE_DUR else 'x'
                print(f"  {remain:>6}m{mark}", end='')
                if remain >= TLE_DUR:
                    viable_days_t.append(d)
            teacher_viable_days[t.id] = viable_days_t
            print(f"  {len(viable_days_t)}/{len(days)}")

        # ── 5. Cross-Day Feasibility ─────────────────────────────────────
        hdr("5. Cross-Day Feasibility Check")

        def has_contiguous_slot(teacher, day, duration):
            busy = t_busy[teacher.id][day]
            scan = SHIFT_START
            while scan + duration <= SHIFT_END:
                in_break = any(bs <= scan < be for bs, be in BREAKS)
                if in_break:
                    scan = BREAKS[0][1]
                    continue
                crosses = any(
                    not (scan + duration <= bs or scan >= be)
                    for bs, be in BREAKS
                )
                if crosses:
                    scan += 5
                    continue
                candidate = set(range(scan, scan + duration, 5))
                if candidate.isdisjoint(busy):
                    return True, scan
                scan += 5
            return False, None

        print(f"\n  Checking valid {TLE_DUR}-min placement per day:\n")
        day_has_valid = {}
        for d in days:
            valid_on_day = []
            for t in eligible:
                used = len(t_busy[t.id][d]) * 5
                if used + TLE_DUR > daily_max[t.id]:
                    continue
                found, slot_start = has_contiguous_slot(t, d, TLE_DUR)
                if found:
                    valid_on_day.append((t, slot_start))

            day_has_valid[d] = valid_on_day
            status = f"OK  {len(valid_on_day)} teacher(s) viable" if valid_on_day else "FAIL  no valid teacher+slot"
            print(f"  {d:<12}: [{status}]")
            for t, slot in valid_on_day:
                print(f"               -> {t.name:<20} free slot from {m2t(slot)}")

        days_with_valid = [d for d, v in day_has_valid.items() if v]
        days_no_valid   = [d for d, v in day_has_valid.items() if not v]

        # ── 6. Slot Fragmentation ────────────────────────────────────────
        hdr("6. Slot Fragmentation Analysis")

        print(f"\n  Checking: has free minutes >= {TLE_DUR} but no contiguous {TLE_DUR}-min block?\n")

        fragmentation_found = False
        for t in eligible:
            print(f"  Teacher: {t.name}")
            for d in days:
                busy   = t_busy[t.id][d]
                used   = len(busy) * 5
                remain = daily_max[t.id] - used
                found, _ = has_contiguous_slot(t, d, TLE_DUR)

                if remain >= TLE_DUR and not found:
                    # Fragmented: build free spans
                    spans = []
                    span_start = None
                    for slot in range(SHIFT_START, SHIFT_END, 5):
                        if any(bs <= slot < be for bs, be in BREAKS):
                            if span_start is not None:
                                spans.append((span_start, slot))
                                span_start = None
                            continue
                        if slot not in busy:
                            if span_start is None:
                                span_start = slot
                        else:
                            if span_start is not None:
                                spans.append((span_start, slot))
                                span_start = None
                    if span_start is not None:
                        spans.append((span_start, SHIFT_END))

                    span_strs = [f"{m2t(s)}-{m2t(e)} ({e-s}m)" for s, e in spans]
                    print(f"    {d:<12} [FRAGMENTED] {remain}m free, no {TLE_DUR}m block")
                    print(f"               Free spans: {', '.join(span_strs) or 'none'}")
                    fragmentation_found = True
                elif remain < TLE_DUR:
                    print(f"    {d:<12} [EXHAUSTED]  only {remain}m free")
                else:
                    print(f"    {d:<12} [OK]         {remain}m free, contiguous block available")

        # ── 7. FC Decision Trace ─────────────────────────────────────────
        hdr("7. FC Decision Trace")

        target_days = days_no_valid if days_no_valid else days[:2]
        print(f"\n  Tracing FC rejection for TLE on days with no valid placement:\n")

        for d in target_days:
            print(f"  Day: {d}")
            all_rejected = True
            for t in eligible:
                busy  = t_busy[t.id][d]
                used  = len(busy) * 5

                # Stage 1: load cap
                if used + TLE_DUR > daily_max[t.id]:
                    print(f"    {t.name:<20} STAGE 1 FAIL: load cap "
                          f"({used}m + {TLE_DUR}m > {daily_max[t.id]}m)")
                    continue

                # Stage 2: contiguous slot
                found, slot = has_contiguous_slot(t, d, TLE_DUR)
                if not found:
                    remain = daily_max[t.id] - used
                    if remain >= TLE_DUR:
                        print(f"    {t.name:<20} STAGE 2 FAIL: FRAGMENTATION "
                              f"({remain}m free, no {TLE_DUR}m contiguous slot)")
                    else:
                        print(f"    {t.name:<20} STAGE 2 FAIL: fully packed in shift")
                    continue

                print(f"    {t.name:<20} PASSED -- would place at {m2t(slot)}")
                all_rejected = False

            if all_rejected:
                print(f"  --> FC FIRES: 'Teachers busy' for TLE on {d}")

        # ── 8. Final Classification ──────────────────────────────────────
        hdr("8. FINAL CLASSIFICATION")

        truly_no_teacher = (len(days_with_valid) == 0)

        print()
        if truly_no_teacher and not fragmentation_found:
            verdict = "GREEN  TEACHER SHORTAGE"
            sub     = "All eligible TLE teachers are globally exhausted across all days."
            action  = "Add more TLE teachers or increase max_hours_per_day."
        elif truly_no_teacher and fragmentation_found:
            verdict = "RED  HYBRID (shortage + fragmentation)"
            sub     = ("Some days: load exhaustion. Other days: fragmentation. "
                       "Both factors prevent placement.")
            action  = "Reduce prior session fragmentation on high-load days AND review teacher count."
        elif not truly_no_teacher:
            verdict = "YELLOW  SLOT CONFLICT / FRAGMENTATION"
            sub     = (f"Valid TLE placement EXISTS on: {', '.join(days_with_valid)}. "
                       f"FC on other days is NOT a teacher shortage -- the distributor "
                       f"assigned the session to a day with no viable contiguous window.")
            action  = ("This is a distributor assignment issue, now addressed by the "
                       "slot-depth richness (Penalty 4) and adjacent-day saturation "
                       "(Penalty 5) improvements. Third-pass recovery handles residual cases.")
        else:
            verdict = "RED  HYBRID (inconclusive)"
            sub     = "Partially exhausted pool with fragmentation on remaining days."
            action  = "Inspect per-day spans above for root cause."

        print(f"  VERDICT : {verdict}")
        print(f"  DETAIL  : {sub}")
        print(f"  ACTION  : {action}")
        print(f"\n  METRICS:")
        print(f"    Eligible TLE teachers         : {len(eligible)}")
        print(f"    Days with valid placement     : {len(days_with_valid)}  "
              f"({', '.join(days_with_valid) or 'none'})")
        print(f"    Days with NO valid placement  : {len(days_no_valid)}  "
              f"({', '.join(days_no_valid) or 'none'})")
        print(f"    Any teacher weekly exhausted  : {'YES' if any_weekly_exhausted else 'NO'}")
        print(f"    All teachers weekly exhausted : {'YES' if all_weekly_exhausted else 'NO'}")
        print(f"    Slot fragmentation detected   : {'YES' if fragmentation_found else 'NO'}")
        print(f"\n{'='*70}\n")


if __name__ == '__main__':
    run()
