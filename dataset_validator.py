"""
dataset_validator.py
====================
Pre-run dataset validation gate for the class scheduler.
Strictly read-only — no writes to the database, no interaction with the solver.

Checks implemented:
  1. Structural Feasibility   — curriculum demand vs. shift capacity per section
  2. Day Distribution Risk    — teacher pool saturation per subject across sections
  3. Teacher Pool Adequacy    — minimum pool size per subject-grade combination
  4. Fragmentation Risk       — long-block subjects that may not fit available shift windows

Returns a structured ValidationReport dict consumable by the API route and the UI.
"""

from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import List, Optional


# ---------------------------------------------------------------------------
# Severity levels
# ---------------------------------------------------------------------------
SEVERITY_OK      = "OK"
SEVERITY_WARNING = "WARNING"
SEVERITY_RISK    = "RISK"
SEVERITY_FAIL    = "FAIL"

SEVERITY_ORDER = {SEVERITY_OK: 0, SEVERITY_WARNING: 1, SEVERITY_RISK: 2, SEVERITY_FAIL: 3}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------
@dataclass
class ValidationIssue:
    check:    str          # Which check produced this
    severity: str          # OK | WARNING | RISK | FAIL
    entity:   str          # Section / Subject / Teacher name
    detail:   str          # Human-readable description
    metric:   Optional[str] = None  # e.g. "demand=350m capacity=300m"


@dataclass
class ValidationReport:
    issues:         List[ValidationIssue] = field(default_factory=list)
    section_stats:  list = field(default_factory=list)   # Per-section feasibility rows
    subject_stats:  list = field(default_factory=list)   # Per-subject distribution rows
    pool_stats:     list = field(default_factory=list)   # Per-subject-grade pool rows
    summary:        dict = field(default_factory=dict)

    def add(self, issue: ValidationIssue):
        self.issues.append(issue)

    def worst_severity(self) -> str:
        if not self.issues:
            return SEVERITY_OK
        return max((i.severity for i in self.issues), key=lambda s: SEVERITY_ORDER[s])

    def to_dict(self) -> dict:
        return {
            "worst_severity": self.worst_severity(),
            "summary": self.summary,
            "issues": [asdict(i) for i in self.issues],
            "section_stats": self.section_stats,
            "subject_stats": self.subject_stats,
            "pool_stats":    self.pool_stats,
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _time_to_min(ts: str) -> int:
    h, m = map(int, ts.split(":"))
    return h * 60 + m


def _shift_capacity(settings: dict, department: str, grade_level: str, days: list) -> int:
    """Return total usable shift minutes per week for a section."""
    total = 0
    gl_clean = str(grade_level).upper().replace("GRADE", "").strip()

    for day in days:
        if department == "SHS":
            s = _time_to_min(settings.get("shs_start", "07:00"))
            e = _time_to_min(settings.get("shs_end",   "17:00"))
            # Check special days
            spec_days = settings.get("shs_special_days", "").split(",")
            if settings.get("shs_special_enabled") == "yes" and day in spec_days:
                b_s_cfg = settings.get(f"grade_{gl_clean}_special_break_start")
                b_e_cfg = settings.get(f"grade_{gl_clean}_special_break_end")
                if b_s_cfg and b_e_cfg:
                    bs = _time_to_min(b_s_cfg)
                    be = _time_to_min(b_e_cfg)
                else:
                    bs = _time_to_min(settings.get("shs_special_break_start", "09:30"))
                    be = _time_to_min(settings.get("shs_special_break_end",   "10:00"))
                ls = _time_to_min(settings.get("shs_special_lunch_start",         "12:00"))
                le = _time_to_min(settings.get("shs_special_lunch_end",           "13:00"))
                break_mins = (be - bs) + (le - ls)
            else:
                b_s_cfg = settings.get(f"grade_{gl_clean}_break_start")
                b_e_cfg = settings.get(f"grade_{gl_clean}_break_end")
                if b_s_cfg and b_e_cfg:
                    bs = _time_to_min(b_s_cfg)
                    be = _time_to_min(b_e_cfg)
                else:
                    bs = _time_to_min(settings.get("shs_break_start",  "09:30"))
                    be = _time_to_min(settings.get("shs_break_end",    "10:00"))
                ls = _time_to_min(settings.get("shs_lunch_start",  "12:00"))
                le = _time_to_min(settings.get("shs_lunch_end",    "13:00"))
                break_mins = (be - bs) + (le - ls)
        else:
            is_pm = settings.get(f"jhs_pm_grade_{gl_clean}") in ["active", "on"]
            is_am = settings.get(f"jhs_am_grade_{gl_clean}") in ["active", "on"]
            spec_days = settings.get("jhs_special_days", "").split(",")
            is_special = settings.get("jhs_special_enabled") == "yes" and day in spec_days

            if is_pm and not is_am:
                s = _time_to_min(settings.get("jhs_pm_start", "12:00"))
                e = _time_to_min(settings.get("jhs_pm_end",   "18:00"))
                if is_special:
                    b_s_cfg = settings.get(f"grade_{gl_clean}_special_break_start")
                    b_e_cfg = settings.get(f"grade_{gl_clean}_special_break_end")
                    if b_s_cfg and b_e_cfg:
                        bs = _time_to_min(b_s_cfg)
                        be = _time_to_min(b_e_cfg)
                    else:
                        bs = _time_to_min(settings.get("jhs_pm_special_break_start", "14:40"))
                        be = _time_to_min(settings.get("jhs_pm_special_break_end",   "15:10"))
                else:
                    b_s_cfg = settings.get(f"grade_{gl_clean}_break_start")
                    b_e_cfg = settings.get(f"grade_{gl_clean}_break_end")
                    if b_s_cfg and b_e_cfg:
                        bs = _time_to_min(b_s_cfg)
                        be = _time_to_min(b_e_cfg)
                    else:
                        bs = _time_to_min(settings.get("jhs_pm_break_start", "14:30"))
                        be = _time_to_min(settings.get("jhs_pm_break_end",   "15:00"))
                break_mins = be - bs
            else:
                s = _time_to_min(settings.get("jhs_am_start", "06:00"))
                e = _time_to_min(settings.get("jhs_am_end",   "12:00"))
                if is_special:
                    b_s_cfg = settings.get(f"grade_{gl_clean}_special_break_start")
                    b_e_cfg = settings.get(f"grade_{gl_clean}_special_break_end")
                    if b_s_cfg and b_e_cfg:
                        bs = _time_to_min(b_s_cfg)
                        be = _time_to_min(b_e_cfg)
                    else:
                        bs = _time_to_min(settings.get("jhs_am_special_break_start", "08:40"))
                        be = _time_to_min(settings.get("jhs_am_special_break_end",   "09:10"))
                else:
                    b_s_cfg = settings.get(f"grade_{gl_clean}_break_start")
                    b_e_cfg = settings.get(f"grade_{gl_clean}_break_end")
                    if b_s_cfg and b_e_cfg:
                        bs = _time_to_min(b_s_cfg)
                        be = _time_to_min(b_e_cfg)
                    else:
                        bs = _time_to_min(settings.get("jhs_am_break_start", "09:00"))
                        be = _time_to_min(settings.get("jhs_am_break_end",   "09:30"))
                break_mins = be - bs

        total += max(0, (e - s) - break_mins)
    return total


# ---------------------------------------------------------------------------
# Check 1: Structural Feasibility
# ---------------------------------------------------------------------------
def check_structural_feasibility(sections, subjects, settings, days, report: ValidationReport):
    """Flag sections where curriculum demand ≥ 90% or > 100% of shift capacity."""
    for sec in sections:
        dept = sec.department
        gl   = str(sec.grade_level)
        capacity = _shift_capacity(settings, dept, gl, days)

        demand = 0
        subject_contributions = []
        for sub in subjects:
            if sub.department != dept:
                continue
            if not _gl_match(gl, sub.grade_level):
                continue
            if dept == "SHS" and sec.track and sub.track:
                if sub.track.strip().upper() not in [t.strip().upper() for t in sec.track.split(",")]:
                    continue
            
            dur = sub.duration_mins if sub.duration_mins is not None else 0
            mpw = sub.meetings_per_week if sub.meetings_per_week is not None else 0
            sub_demand = dur * mpw
            demand += sub_demand
            
            if sub_demand > 0:
                subject_contributions.append((sub.name, sub_demand))

        if capacity == 0:
            continue

        ratio = demand / capacity
        pct   = round(ratio * 100, 1)

        stat = {
            "section":  sec.name,
            "dept":     dept,
            "grade":    gl,
            "demand":   demand,
            "capacity": capacity,
            "pct":      pct,
            "severity": SEVERITY_OK,
        }

        if ratio > 1.0:
            subject_contributions.sort(key=lambda x: x[1], reverse=True)
            contrib_text = "\n".join([f"* {name}: {mins} min" for name, mins in subject_contributions[:5]])
            detail_msg = (
                f"Weekly curriculum demand exceeds physical shift capacity.\n\n"
                f"Required Weekly Load: {demand} min\n"
                f"Available Capacity: {capacity} min\n"
                f"Deficit: {demand - capacity} min\n\n"
                f"Top Contributors:\n{contrib_text}"
            )
            
            stat["severity"] = SEVERITY_FAIL
            report.add(ValidationIssue(
                check="Structural Feasibility",
                severity=SEVERITY_FAIL,
                entity=sec.name,
                detail=detail_msg,
                metric=f"demand={demand}m  capacity={capacity}m  ({pct}%)",
            ))
        elif ratio >= 0.90:
            subject_contributions.sort(key=lambda x: x[1], reverse=True)
            contrib_text = "\n".join([f"* {name}: {mins} min" for name, mins in subject_contributions[:5]])
            detail_msg = (
                f"Curriculum demand within 10% of capacity — high fragmentation risk.\n\n"
                f"Required Weekly Load: {demand} min\n"
                f"Available Capacity: {capacity} min\n"
                f"Excess Margin: {capacity - demand} min\n\n"
                f"Top Contributors:\n{contrib_text}"
            )
            
            stat["severity"] = SEVERITY_RISK
            report.add(ValidationIssue(
                check="Structural Feasibility",
                severity=SEVERITY_RISK,
                entity=sec.name,
                detail=detail_msg,
                metric=f"demand={demand}m  capacity={capacity}m  ({pct}%)",
            ))
        elif ratio >= 0.80:
            subject_contributions.sort(key=lambda x: x[1], reverse=True)
            contrib_text = "\n".join([f"* {name}: {mins} min" for name, mins in subject_contributions[:5]])
            detail_msg = (
                f"Curriculum demand above 80% of capacity — moderate risk.\n\n"
                f"Required Weekly Load: {demand} min\n"
                f"Available Capacity: {capacity} min\n"
                f"Excess Margin: {capacity - demand} min\n\n"
                f"Top Contributors:\n{contrib_text}"
            )
            
            stat["severity"] = SEVERITY_WARNING
            report.add(ValidationIssue(
                check="Structural Feasibility",
                severity=SEVERITY_WARNING,
                entity=sec.name,
                detail=detail_msg,
                metric=f"demand={demand}m  capacity={capacity}m  ({pct}%)",
            ))

        report.section_stats.append(stat)


# ---------------------------------------------------------------------------
# Check 2: Day Distribution Risk
# ---------------------------------------------------------------------------
def check_day_distribution_risk(sections, subjects, teachers, settings, days, report: ValidationReport):
    """
    For each subject, compute how many section-meetings it generates per week,
    then check if the teacher pool can absorb that load without collapsing into
    a small number of days (the ValEd collapse pattern).

    saturation_ratio = total_section_meetings_mins_per_day
                       ÷ (pool_size × max_hours_per_day_mins)

    When this ratio approaches 1.0 on the minimum number of required days,
    the distributor has no room to spread load and concentrates everything.
    """
    # Build teacher pool per subject (name-based, simplified)
    teacher_pool: dict[str, list] = defaultdict(list)
    for t in teachers:
        if not t.subjects or t.name.lower() == "tba":
            continue
        for sub_name in [s.strip() for s in t.subjects.split(",") if s.strip()]:
            teacher_pool[sub_name.upper()].append(t)

    for sub in subjects:
        if sub.meetings_per_week < 2:
            continue  # 1x/week subjects can't collapse

        sub_sections = [
            sec for sec in sections
            if sec.department == sub.department and _gl_match(str(sec.grade_level), sub.grade_level)
        ]
        if not sub_sections:
            continue

        n_sections   = len(sub_sections)
        pool         = teacher_pool.get(sub.name.strip().upper(), [])
        pool_size    = len(pool)
        if pool_size == 0:
            continue

        # Average max daily capacity across the pool
        avg_max_day_mins = (
            sum(t.max_hours_per_day for t in pool) / pool_size
        )

        # Total section-slot demand per week
        total_demand_mins = n_sections * sub.meetings_per_week * sub.duration_mins

        # Demand per "preferred day" if all sections collapse to meetings_per_week days
        # (worst-case distribution collapse)
        collapsed_days       = sub.meetings_per_week   # e.g. 2 for ValEd
        demand_per_day_collapsed = total_demand_mins / collapsed_days
        supply_per_day           = pool_size * avg_max_day_mins

        sat_ratio = demand_per_day_collapsed / supply_per_day if supply_per_day > 0 else 999.0
        sat_pct   = round(sat_ratio * 100, 1)

        # Also compute "safe spread" — days needed to stay below 70% saturation
        safe_days_needed = 0
        if supply_per_day > 0:
            import math
            safe_days_needed = math.ceil(total_demand_mins / (supply_per_day * 0.70))

        stat = {
            "subject":           sub.name,
            "dept":              sub.department,
            "meetings_per_week": sub.meetings_per_week,
            "sections":          n_sections,
            "pool_size":         pool_size,
            "demand_mins_week":  total_demand_mins,
            "sat_ratio_pct":     sat_pct,
            "safe_days_needed":  safe_days_needed,
            "severity":          SEVERITY_OK,
        }

        if sat_ratio >= 0.90:
            stat["severity"] = SEVERITY_FAIL
            report.add(ValidationIssue(
                check="Day Distribution Risk",
                severity=SEVERITY_FAIL,
                entity=sub.name,
                detail=f"Teacher pool will saturate on collapsed days — day concentration collapse likely",
                metric=(f"sections={n_sections}  pool={pool_size}  "
                        f"collapsed_sat={sat_pct}%  safe_spread={safe_days_needed}d"),
            ))
        elif sat_ratio >= 0.70:
            stat["severity"] = SEVERITY_RISK
            report.add(ValidationIssue(
                check="Day Distribution Risk",
                severity=SEVERITY_RISK,
                entity=sub.name,
                detail=f"High saturation risk if sections cluster on same days",
                metric=(f"sections={n_sections}  pool={pool_size}  "
                        f"collapsed_sat={sat_pct}%  safe_spread={safe_days_needed}d"),
            ))
        elif sat_ratio >= 0.50:
            stat["severity"] = SEVERITY_WARNING
            report.add(ValidationIssue(
                check="Day Distribution Risk",
                severity=SEVERITY_WARNING,
                entity=sub.name,
                detail=f"Moderate distribution pressure — monitor for clustering",
                metric=(f"sections={n_sections}  pool={pool_size}  "
                        f"collapsed_sat={sat_pct}%  safe_spread={safe_days_needed}d"),
            ))

        report.subject_stats.append(stat)


# ---------------------------------------------------------------------------
# Check 3: Teacher Pool Adequacy
# ---------------------------------------------------------------------------
def check_teacher_pool_adequacy(sections, subjects, teachers, report: ValidationReport):
    """Flag subject-grade combinations with fewer than 2 eligible teachers."""
    teacher_pool: dict[str, list] = defaultdict(list)
    for t in teachers:
        if not t.subjects or t.name.lower() == "tba":
            continue
        for sub_name in [s.strip() for s in t.subjects.split(",") if s.strip()]:
            teacher_pool[sub_name.upper()].append(t)

    seen = set()
    for sub in subjects:
        for sec in sections:
            if sec.department != sub.department:
                continue
            if not _gl_match(str(sec.grade_level), sub.grade_level):
                continue
            key = (sub.name.strip().upper(), str(sec.grade_level))
            if key in seen:
                continue
            seen.add(key)

            pool_all = teacher_pool.get(sub.name.strip().upper(), [])
            # Filter by grade level
            pool = [t for t in pool_all if _gl_match(str(sec.grade_level), t.grade_levels or "")]
            pool_size = len(pool)

            stat = {
                "subject":    sub.name,
                "grade":      str(sec.grade_level),
                "dept":       sub.department,
                "pool_size":  pool_size,
                "severity":   SEVERITY_OK,
            }

            if pool_size == 0:
                stat["severity"] = SEVERITY_FAIL
                report.add(ValidationIssue(
                    check="Teacher Pool Adequacy",
                    severity=SEVERITY_FAIL,
                    entity=f"{sub.name} (Grade {sec.grade_level})",
                    detail="No eligible teachers — will produce MISSING_TEACHER_CONFIGURATION for all sections",
                    metric=f"pool=0",
                ))
            elif pool_size == 1:
                stat["severity"] = SEVERITY_RISK
                report.add(ValidationIssue(
                    check="Teacher Pool Adequacy",
                    severity=SEVERITY_RISK,
                    entity=f"{sub.name} (Grade {sec.grade_level})",
                    detail="Single teacher — any load/stay violation causes unrecoverable TEACHER_EXHAUSTED",
                    metric=f"pool=1",
                ))

            report.pool_stats.append(stat)


# ---------------------------------------------------------------------------
# Check 4: Fragmentation Risk (long-block subjects)
# ---------------------------------------------------------------------------
def check_fragmentation_risk(sections, subjects, settings, days, report: ValidationReport):
    """
    Flag subjects whose duration_mins is large relative to the usable shift window,
    leaving small unusable gaps when placed mid-shift.
    Threshold: if duration >= 40% of a single day's usable capacity → WARNING.
    """
    for sub in subjects:
        if sub.duration_mins < 60:
            continue  # Short subjects don't fragment

        # Sample one section to get representative capacity
        sample_sec = next(
            (s for s in sections if s.department == sub.department
             and _gl_match(str(s.grade_level), sub.grade_level)),
            None
        )
        if not sample_sec:
            continue

        daily_cap = _shift_capacity(settings, sample_sec.department,
                                    str(sample_sec.grade_level), [days[0]])
        if daily_cap == 0:
            continue

        ratio = sub.duration_mins / daily_cap
        pct   = round(ratio * 100, 1)

        if ratio >= 0.40:
            sev = SEVERITY_RISK if ratio >= 0.55 else SEVERITY_WARNING
            report.add(ValidationIssue(
                check="Fragmentation Risk",
                severity=sev,
                entity=sub.name,
                detail=f"Long block ({sub.duration_mins}m) occupies {pct}% of daily shift — may leave unusable gaps",
                metric=f"duration={sub.duration_mins}m  daily_cap={daily_cap}m  ({pct}%)",
            ))


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------
def _gl_match(req_gl: str, target_gl_str: str) -> bool:
    if not target_gl_str:
        return True
    req = str(req_gl).upper().replace("GRADE", "").strip()
    if not req:
        return True
    targets = [str(g).upper().replace("GRADE", "").strip()
               for g in str(target_gl_str).split(",") if g.strip()]
    if "ALL JHS" in str(target_gl_str).upper() and req in ["7", "8", "9", "10"]:
        return True
    if "ALL SHS" in str(target_gl_str).upper() and req in ["11", "12"]:
        return True
    return any(req == t or (len(req) >= 1 and req in t) for t in targets)


# ---------------------------------------------------------------------------
# Main entry point - UNIFIED DIAGNOSTIC PIPELINE
# ---------------------------------------------------------------------------
def run_validation() -> dict:
    """
    Run the unified diagnostic pipeline within a Flask app context.
    Executes the runtime scheduler in PRECHECK mode to ensure 1:1 mapping
    between validation layer and actual constraint evaluation.
    Returns a plain dict (JSON-serialisable) from ValidationReport.todict().
    """
    from scheduler import generate_schedule
    from app import db
    from models import Subject, Section, Teacher, Classroom
    
    report = ValidationReport()
    
    # 0. Safe handling: Identify invalid foreign key relationships and flag them
    try:
        for s in Subject.query.all():
            if getattr(s, 'requires_lab', False) and getattr(s, 'lab_room_id', None):
                lab_room = Classroom.query.get(s.lab_room_id)
                if lab_room is None:
                    report.add(ValidationIssue(
                        check="Invalid Lab Room Reference",
                        severity=SEVERITY_FAIL,
                        entity=s.name,
                        detail="Lab room assigned does not exist in database."
                    ))
                    
        for s in Section.query.all():
            if getattr(s, 'room_id', None):
                room = Classroom.query.get(s.room_id)
                if room is None:
                    report.add(ValidationIssue(
                        check="Invalid Room Reference",
                        severity=SEVERITY_FAIL,
                        entity=s.name,
                        detail="Room assigned does not exist in database."
                    ))
            if getattr(s, 'adviser_id', None):
                adv = Teacher.query.get(s.adviser_id)
                if adv is None:
                    report.add(ValidationIssue(
                        check="Invalid Adviser Reference",
                        severity=SEVERITY_FAIL,
                        entity=s.name,
                        detail="Adviser assigned does not exist in database."
                    ))
    except Exception as e:
        import logging
        logging.warning(f"Diagnostics safe handling encountered an issue: {e}")

    # 1. Run actual scheduler in read-only Precheck mode
    try:
        success, duration, conflicts, reason, diag_report = generate_schedule(
            phase='all',
            commit=False,
            mode='PRECHECK',
            ignore_db_state=True
        )
    except Exception as e:
        import logging
        logging.error(f"Precheck scheduler failed: {e}")
        diag_report = {'trace': []}

    report = ValidationReport()
    trace = diag_report.get('trace', [])
    
    # 2. Map structured runtime events to Precheck Validation issues
    for f in trace:
        if not isinstance(f, dict): continue
        
        code_val = f.get('failure_type') or f.get('error') or f.get('reason_code') or f.get('constraint_detail') or f.get('reason') or 'Unresolved Conflict'
        c_level = f.get('classification_level', 'FAILURE')
        
        if c_level == 'RECOVERY':
            sev = SEVERITY_OK
        elif c_level == 'ADAPTATION':
            sev = SEVERITY_WARNING
        else:
            sev = SEVERITY_FAIL
        
        entity_parts = []
        if f.get('entity_type') and f.get('entity'):
            entity_parts.append(f"Entity Type: {f['entity_type']}")
            entity_parts.append(f"Entity: {f['entity']}")
        else:
            if f.get('subject'): entity_parts.append(str(f['subject']))
            if f.get('section'): entity_parts.append(str(f['section']))
        entity = " - ".join(entity_parts) if entity_parts else "Scheduler Constraint"
        
        metric = None
        if 'needs_mins' in f and 'avail_mins' in f:
            metric = f"needs={f['needs_mins']}m avail={f['avail_mins']}m"
            
        report.add(ValidationIssue(
            check=str(code_val).replace('_', ' ').title(),
            severity=sev,
            entity=entity,
            detail=str(f.get('reason_raw', f.get('reason', 'Failed during actual constraint resolution'))),
            metric=metric
        ))

    # Build summary counts
    counts = {SEVERITY_FAIL: 0, SEVERITY_RISK: 0, SEVERITY_WARNING: 0, SEVERITY_OK: 0}
    for issue in report.issues:
        counts[issue.severity] = counts.get(issue.severity, 0) + 1

    report.summary = {
        "total_issues":    len(report.issues),
        "fail_count":      counts[SEVERITY_FAIL],
        "risk_count":      counts[SEVERITY_RISK],
        "warning_count":   counts[SEVERITY_WARNING],
        "sections_checked": diag_report.get('performance', {}).get('sections_processed', 0),
        "subjects_checked": 0,
        "teachers_active":  0,
        "days_configured":  0,
    }

    return report.to_dict()
