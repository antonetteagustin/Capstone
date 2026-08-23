import os

def load_env_file():
    env_path = os.path.join(os.path.dirname(__file__), '.env')
    if os.path.exists(env_path):
        try:
            with open(env_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    if '=' in line:
                        key, val = line.split('=', 1)
                        key = key.strip()
                        val = val.strip().strip("'").strip('"')
                        os.environ[key] = val
            print("[Env Config] Loaded environment variables from .env file.")
        except Exception as e:
            print(f"[Env Config Warning] Failed to read .env file: {e}")

load_env_file()

from flask import Flask, render_template, redirect, url_for, flash, request, jsonify, session, send_file, abort
import pandas as pd
import io
import json
from datetime import datetime, timedelta
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import threading
import time
import docx
from docx.shared import Pt, RGBColor, Inches, Mm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import re
import hashlib

def natural_sort_key(s):
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', str(s))]

def sanitize_filename(name):
    """Removes invalid filename characters and truncates to safe length."""
    # Keep only alphanumeric, spaces, underscores, and dashes
    s = str(name)
    s = "".join([c for c in s if c.isalnum() or c in (' ', '_', '-')]).strip()
    return s[:100] if s else "Download"

def get_export_filename(is_bulk, view_type, entity_or_filter, format_type):
    if is_bulk:
        view_map = {'section': 'Sections', 'teacher': 'Teachers', 'classroom': 'Classrooms'}
        view_title = view_map.get(view_type, view_type.capitalize())
        filter_str = str(entity_or_filter)
        if filter_str.lower() == 'all':
            filter_str = ''
        else:
            filter_str = "".join([c for c in filter_str if c.isalnum()])
        
        base_name = f"GroupedExport_{view_title}{filter_str}_{format_type}"
    else:
        entity = entity_or_filter
        if view_type == 'section':
            name_part = f"{entity.grade_level}{entity.name}"
        else:
            name_part = entity.name
        
        safe_name = "".join(c for c in str(name_part) if c.isalnum())
        base_name = f"{safe_name}_{format_type}"
    
    ext_map = {'PDF': '.pdf', 'DOC': '.docx', 'XLSX': '.xlsx'}
    ext = ext_map.get(format_type, '.pdf')
    
    return f"{base_name}{ext}", base_name

# Global state for background scheduler
scheduler_status = {
    'running': False,
    'progress': 0,
    'message': 'No active generation.',
    'last_result': None,
    'cancel_requested': False
}
from models import db, User, Teacher, Classroom, Section, Subject, Setting, Schedule, ScheduleRun, ActivityLog, TeacherGradeLevel, TLEBatch, TLEBatchSection, Track, TeacherAssignmentTarget

def log_activity(actor_username, role, action, module):
    try:
        log = ActivityLog(
            actor_username=actor_username,
            role=role,
            action=action,
            module=module,
            timestamp=datetime.now()
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        print(f"Error logging activity: {e}")

SUBJECT_COLOR_MAPPING = [
    # SHS Distinct Specific Subjects (Matched first to prevent broad alias hijacking)
    ('#38BDF8', ['GEN MATH', 'GENERAL MATHEMATICS']),
    ('#86EFAC', ['PHYSICAL SCIENCE']),
    ('#7DD3FC', ['GEN PHY', 'PHYSICS']),
    ('#6EE7B7', ['GEN BIO', 'BIOLOGY']),
    ('#A5B4FC', ['BASIC CAL']),
    ('#818CF8', ['PRE-CAL', 'PRE CAL', 'PRECAL']),
    ('#A78BFA', ['RESEARCH IN DAILY LIFE 1', 'PR 1', 'PRACTICAL RESEARCH 1']),
    ('#8B5CF6', ['RESEARCH IN DAILY LIFE 2', 'PR 2', 'PRACTICAL RESEARCH 2']),
    ('#C084FC', ['RESEARCH PROJECT']),
    ('#F9A8D4', ['DISCIPLINES AND ASS', 'DASS']),
    ('#FDA4AF', ['DISCIPLINES AND ISS', 'DISS']),
    ('#BEF264', ['EARTH AND LIFE SCIENCE', 'EALS', 'EARTH SCIENCE']),
    ('#D9F99D', ['INTRO TO WRB', 'WRB', 'IWRBS']),
    ('#A7F3D0', ['EAPP', 'ENGLISH FOR ACADEMIC']),
    ('#FCA5A5', ['CREATIVE WRITING']),
    ('#C4B5FD', ['MIL', 'MEDIA AND INFORMATION LITERACY']),
    ('#F472B6', ['ORALCOM', 'ORAL COMMUNICATION']),
    ('#5EEAD4', ['E-TECH', 'ETECH']),
    ('#F87171', ['PEH', 'HOPE']),
    ('#F43F5E', ['PERDEV', 'PERSONAL DEVELOPMENT']),
    ('#94A3B8', ['WORK IMMERSION']),
    ('#D8B4FE', ['UCSP', 'USCP', 'UNDERSTANDING CULTURE']),
    ('#FCD34D', ['ENTREPRENEURSHIP', 'ENTREP']),
    ('#93C5FD', ['CSS']),
    ('#FDBA74', ['PROGRAMMING']),
    ('#FB923C', ['KOMPAN', 'KPWKP']),
    ('#FDE68A', ['GEN CHEM', 'CHEMISTRY', 'BCHS']),
    ('#FECACA', ['PPG', 'PHILIPPINE POLITICS']),
    ('#BFDBFE', ['IPHP', 'PHILOSOPHY']),
    ('#DDD6FE', ['FPL', 'PILING LARANGAN']),
    ('#34D399', ['CREATIVE NONFICTION']),
    ('#99F6E4', ['TECHNICAL DRAFTING']),
    ('#FBCFE8', ['SIC']),
    ('#10B981', ['COMPUTER NETWORKING']),
    ('#60A5FA', ['ICT']),
    
    # Broad/JHS Core Subjects (Matched last)
    ('#FF99CC', ['ENGLISH']),
    ('#66CCFF', ['MATH', 'MATHEMATICS']),
    ('#66FF99', ['SCIENCE']),
    ('#FFB366', ['FILIPINO']),
    ('#CC99FF', ['MAPEH']),
    ('#D2B48C', ['TLE']),
    ('#FDE047', ['ARALING PANLIPUNAN', 'AP']),
    ('#4ADE80', ['VALUES EDUCATION', 'ESP', 'VE', 'EDUKASYON SA PAGPAPAKATAO']),
]

import logging

# Safeguard: Prevent accidental duplicate color assignments
_seen_colors_map = {}
_color_conflicts = []

for _color, _aliases in SUBJECT_COLOR_MAPPING:
    if _color in _seen_colors_map:
        conflict_msg = f"Duplicate color assignment {_color} detected! Attempted by {_aliases}, already assigned to {_seen_colors_map[_color]}."
        logging.warning(conflict_msg)
        _color_conflicts.append(conflict_msg)
    else:
        _seen_colors_map[_color] = _aliases

if _color_conflicts:
    raise ValueError("Safeguard Error: One or more duplicate color assignments found in SUBJECT_COLOR_MAPPING.\n" + "\n".join(_color_conflicts))

import re

def get_subject_color(subject):
    if not subject or not subject.name:
        return '#ffffff'
        
    name = str(subject.name).strip().upper()
    # Normalize name: remove spaces, hyphens, and underscores to handle "GenMath", "PRE-CAL" identically
    norm_name = re.sub(r'[\s\-_]', '', name)
    
    for color, aliases in SUBJECT_COLOR_MAPPING:
        for alias in aliases:
            norm_alias = re.sub(r'[\s\-_]', '', str(alias).upper())
            if norm_alias in norm_name:
                return color
                
    # Strict fallback for unrecognized subjects
    return '#e5e7eb'

import hashlib

def validate_section_domain(grade, department):
    """Enforce strict consistency between department and grade level."""
    if department == 'JHS' and str(grade) not in ['7', '8', '9', '10']:
        return False, "Invalid grade for JHS"
    if department == 'SHS' and str(grade) not in ['11', '12']:
        return False, "Invalid grade for SHS"
    return True, None

def get_section_color(section):
    if not section:
        return '#e5e7eb'
        
    # Handle both object and string inputs
    if hasattr(section, 'name'):
        name = str(section.name).strip().upper()
    else:
        name = str(section).strip().upper()
        
    if not name:
        return '#e5e7eb'
        
    # Deterministic HSL generation for guaranteed unique section coloring
    h = 0
    for char in name:
        h = (h * 31 + ord(char))
    
    hue_deg = (h * 37) % 360
    sat_pct = 55 + (h % 20)
    lit_pct = 45 + (h % 25)
    
    # Convert to RGB hex for components that require it (e.g. Excel)
    import colorsys
    r, g, b = colorsys.hls_to_rgb(hue_deg / 360.0, lit_pct / 100.0, sat_pct / 100.0)
    
    return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"

def format_schedule_cell(sch, view_type, slot_time_override=None):
    """
    Centralized formatter to ensure strict parity between web UI and exports.
    Returns a list of strings representing each line of the schedule cell.
    """
    time_str = slot_time_override if slot_time_override else f"{sch.start_time} - {sch.end_time}"
    
    if view_type == 'teacher':
        if sch.batch_id and getattr(sch, 'batch', None):
            batch_secs = [bs.section.name for bs in sch.batch.sections if bs.section]
            sec_display = f"Batch {sch.batch.name} ({', '.join(batch_secs)})"
            room_display = sch.room.name if sch.room else sec_display
        elif sch.section:
            sec_display = f"Grade {sch.section.grade_level} - {sch.section.name}"
            room_display = sch.room.name if sch.room else sch.section.name
        else:
            sec_display = "N/A"
            room_display = sch.room.name if sch.room else "Unassigned"
            
        return [
            sch.subject.name if sch.subject else "Unknown",
            sec_display,
            room_display,
            time_str
        ]
    elif view_type == 'section':
        has_concurrent = hasattr(sch, 'concurrent_tle') and len(sch.concurrent_tle) > 0
        if has_concurrent:
            lines = [
                "TLE Specialization",
                f"Batch {sch.batch.name}" if sch.batch_id and getattr(sch, 'batch', None) else "Specializations"
            ]
        else:
            teacher_name = '--'
            if sch.teacher and sch.teacher.name != 'TBA':
                teacher_name = sch.teacher.name
            elif sch.section and sch.section.adviser:
                from models import Setting
                dept = sch.section.department.lower() if sch.section.department else ''
                extra_sub_setting = Setting.query.filter_by(key=f'{dept}_special_extra_subject').first()
                if extra_sub_setting and sch.subject and sch.subject.name == extra_sub_setting.value.strip():
                    teacher_name = sch.section.adviser.name
                    
            lines = [sch.subject.name if sch.subject else "Unknown", teacher_name]
            if sch.room:
                lines.append(sch.room.name)
        lines.append(time_str)
        return lines
    elif view_type == 'classroom':
        if sch.room and sch.room.building == 'Both':
            if sch.batch_id and getattr(sch, 'batch', None):
                sec_display = f"Batch {sch.batch.name}"
            elif sch.section:
                sec_display = f"Grade {sch.section.grade_level} - {sch.section.name}"
            else:
                sec_display = "N/A"
            teacher_name = sch.teacher.name if sch.teacher and sch.teacher.name != 'TBA' else '--'
            return [
                sch.subject.name if sch.subject else "Unknown",
                f"{teacher_name} | {sec_display}",
                time_str
            ]
        else:
            if sch.batch_id and getattr(sch, 'batch', None):
                batch_secs = [bs.section.name for bs in sch.batch.sections if bs.section]
                sec_display = f"Batch {sch.batch.name} ({', '.join(batch_secs)})"
            elif sch.section:
                sec_display = f"Grade {sch.section.grade_level} - {sch.section.name}"
            else:
                sec_display = "N/A"
                
            lines = [sch.subject.name if sch.subject else "Unknown", sch.teacher.name if sch.teacher and sch.teacher.name != 'TBA' else '--', sec_display, time_str]
            return lines

app = Flask(__name__)

@app.template_filter('parse_json_list')
def parse_json_list(value):
    if not value: return []
    try:
        import json
        parsed = json.loads(value)
        if isinstance(parsed, list):
            return parsed
    except:
        pass
    return [v.strip() for v in value.split(',') if v.strip()]

@app.template_filter('format_gl')
def format_gl(value):
    if not value: return value
    if value == 'All JHS': return 'All JHS Levels'
    if value == 'All SHS': return 'All SHS Levels'
    return value
# Load configuration
app.config['SECRET_KEY'] = 'your-secret-key-here'  # Change this in production
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=1)
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'database.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

with app.app_context():
    try:
        from sqlalchemy import text
        db.session.execute(text("ALTER TABLE subject ADD COLUMN category VARCHAR(50);"))
        db.session.commit()
    except Exception:
        db.session.rollback()

app.jinja_env.globals.update(
    get_subject_color=get_subject_color, 
    get_section_color=get_section_color,
    format_schedule_cell=format_schedule_cell
)

@app.before_request
def check_session_timeout():
    if current_user.is_authenticated:
        now = datetime.now()
        last_active_str = session.get('last_activity')
        
        if last_active_str:
            try:
                last_active = datetime.fromisoformat(last_active_str)
                if now - last_active > timedelta(minutes=15):
                    log_activity(current_user.username, current_user.role, 'Session Expired Logout', 'Authentication')
                    logout_user()
                    session.pop('last_activity', None)
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return jsonify({'error': 'Session expired', 'redirect': url_for('login')}), 401
                    flash('Session Expired. Please log in again.', 'warning')
                    return redirect(url_for('login'))
            except ValueError:
                pass
        
        session['last_activity'] = now.isoformat()

@app.after_request
def add_cache_control_headers(response):
    if not request.path.startswith('/static'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response

# --- AUTO MIGRATION ---
with app.app_context():
    try:
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        # Ensure new tables like ScheduleRun are created
        db.create_all()

        columns = [c['name'] for c in inspector.get_columns('section')]
        if 'is_section_a' not in columns:
            db.session.execute(text("ALTER TABLE section ADD COLUMN is_section_a BOOLEAN DEFAULT 0"))
            db.session.commit()
            print("Auto-migration: Added is_section_a to section table.")
            
        schedule_cols = [c['name'] for c in inspector.get_columns('schedule')]
        if schedule_cols and 'run_id' not in schedule_cols:
            db.session.execute(text("ALTER TABLE schedule ADD COLUMN run_id INTEGER REFERENCES schedule_run(id)"))
            db.session.commit()
            print("Auto-migration: Added run_id to schedule table.")

        if schedule_cols and 'is_soft_break_override' not in schedule_cols:
            db.session.execute(text("ALTER TABLE schedule ADD COLUMN is_soft_break_override BOOLEAN DEFAULT 0"))
            db.session.commit()
            print("Auto-migration: Added is_soft_break_override to schedule table.")

            
        user_columns = [c['name'] for c in inspector.get_columns('user')]
        if 'is_active' not in user_columns:
            db.session.execute(text("ALTER TABLE user ADD COLUMN is_active BOOLEAN DEFAULT 1"))
            db.session.commit()
            print("Auto-migration: Added is_active to user table.")

        if 'password_updated_at' not in user_columns:
            db.session.execute(text("ALTER TABLE user ADD COLUMN password_updated_at DATETIME"))
            db.session.commit()
            print("Auto-migration: Added password_updated_at to user table.")

        if 'is_super_admin' not in user_columns:
            db.session.execute(text("ALTER TABLE user ADD COLUMN is_super_admin BOOLEAN DEFAULT 0"))
            db.session.commit()
            print("Auto-migration: Added is_super_admin to user table.")

        if 'failed_login_attempts' not in user_columns:
            db.session.execute(text("ALTER TABLE user ADD COLUMN failed_login_attempts INTEGER DEFAULT 0"))
            db.session.execute(text("ALTER TABLE user ADD COLUMN locked_until DATETIME"))
            db.session.execute(text("ALTER TABLE user ADD COLUMN security_question VARCHAR(200)"))
            db.session.execute(text("ALTER TABLE user ADD COLUMN security_answer VARCHAR(200)"))
            db.session.execute(text("ALTER TABLE user ADD COLUMN recovery_otp VARCHAR(6)"))
            db.session.execute(text("ALTER TABLE user ADD COLUMN recovery_otp_expiry DATETIME"))
            db.session.execute(text("ALTER TABLE user ADD COLUMN recovery_email VARCHAR(120)"))
            db.session.commit()
            print("Auto-migration: Added security & recovery fields to user table.")

        # Ensure at least one admin is promoted to Super Admin if there are admins but none are Super Admin
        super_admin_exists = User.query.filter_by(role='admin', is_super_admin=True).first() is not None
        if not super_admin_exists:
            first_admin = User.query.filter_by(role='admin').order_by(User.id.asc()).first()
            if first_admin:
                first_admin.is_super_admin = True
                db.session.commit()
                print(f"Auto-migration: Promoted first existing admin '{first_admin.username}' to Super Admin.")
                try:
                    log = ActivityLog(
                        actor_username='system / setup / initial admin creator',
                        role='system',
                        action='Promoted First Admin to Super Admin Account (Migration)',
                        module='Users',
                        timestamp=datetime.now()
                    )
                    db.session.add(log)
                    db.session.commit()
                except Exception as e:
                    print(f"Error logging migration activity: {e}")

        teacher_columns = [c['name'] for c in inspector.get_columns('teacher')]
        if 'is_hybrid' not in teacher_columns:
            db.session.execute(text("ALTER TABLE teacher ADD COLUMN is_hybrid BOOLEAN DEFAULT 0"))
            db.session.commit()
            print("Auto-migration: Added is_hybrid to teacher table.")

        if 'stay_window_hours' not in teacher_columns:
            db.session.execute(text("ALTER TABLE teacher ADD COLUMN stay_window_hours INTEGER DEFAULT 0"))
            db.session.commit()
            print("Auto-migration: Added stay_window_hours to teacher table.")
            
        # --- ORPHAN CLEANUP ON STARTUP ---
        def cleanup_orphans():
            # Teachers
            teacher_users = User.query.filter_by(role='teacher').all()
            for u in teacher_users:
                if not Teacher.query.get(u.related_id):
                    db.session.delete(u)
            # Sections
            student_users = User.query.filter_by(role='student').all()
            for u in student_users:
                if not Section.query.get(u.related_id):
                    db.session.delete(u)
            db.session.commit()
        
        cleanup_orphans()
        print("Startup: Orphaned accounts cleaned up.")
    except Exception as e:
        print(f"Auto-migration failed: {e}")

login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    user = User.query.get(int(user_id))
    if user and user.is_active:
        return user
    return None

@app.context_processor
def inject_school_name():
    setting = Setting.query.filter_by(key='school_name').first()
    sy_setting = Setting.query.filter_by(key='school_year').first()

    return {
        'school_name': setting.value if setting else 'Andres M. Luciano High School',
        'school_year': sy_setting.value if sy_setting else '',
        'get_missing_fields': get_missing_fields,
        'is_complete': is_complete
    }

def time_to_min(t_str):
    if isinstance(t_str, int):
        return t_str
    if not t_str:
        return 0
    t_str = str(t_str).strip()
    try:
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
    except ValueError:
        return 0

def get_visible_schedule_run(include_raw=False):
    """
    DEPRECATED: Use get_visible_schedule_runs() instead for independent JHS/SHS runs.
    """
    actual_run = ScheduleRun.query.filter_by(is_active=True).first()
    pub_setting = Setting.query.filter_by(key='schedules_published').first()
    is_published = pub_setting and pub_setting.value == 'true'
    
    visible_run = actual_run if is_published else None
    
    if include_raw:
        return visible_run, actual_run, is_published
    return visible_run

def get_visible_schedule_runs(include_raw=False):
    """
    Centralized visibility layer for endpoints.
    Returns the visible active ScheduleRuns if schedules are published.
    Otherwise returns an empty list.
    If include_raw is True, returns (visible_runs, actual_active_runs, is_published).
    """
    actual_runs = ScheduleRun.query.filter_by(is_active=True).all()
    pub_setting = Setting.query.filter_by(key='schedules_published').first()
    is_published = pub_setting and pub_setting.value == 'true'
    
    visible_runs = actual_runs if is_published else []
    
    if include_raw:
        return visible_runs, actual_runs, is_published
    return visible_runs

def get_visible_schedule_run_for_department(department, include_raw=False):
    """
    Returns the visible active ScheduleRun specifically for the requested department.
    """
    actual_run = ScheduleRun.query.filter_by(is_active=True, department=department).first()
    pub_setting = Setting.query.filter_by(key='schedules_published').first()
    is_published = pub_setting and pub_setting.value == 'true'
    
    visible_run = actual_run if is_published else None
    
    if include_raw:
        return visible_run, actual_run, is_published
    return visible_run

def min_to_time(m):
    return f"{m//60:02d}:{m%60:02d}"

def get_default_password():
    try:
        setting = Setting.query.filter_by(key='default_password').first()
        if setting and setting.value:
            return setting.value
    except:
        pass
    return '123456'

def normalize_gl(gl):
    if not gl: return gl
    gl_s = str(gl).strip()
    
    # Remove any existing "Grade", "Gr", or "G" prefix or spaces
    clean = re.sub(r'^(Grade|Gr|G)\s*', '', gl_s, flags=re.IGNORECASE)
    
    return clean

import traceback

@app.errorhandler(500)
def handle_500(error):
    with open('crash_log.txt', 'a') as f:
        f.write(f"\n--- {datetime.now()} ---\n")
        f.write(traceback.format_exc())
        f.write("-" * 20 + "\n")
    return "Internal Server Error. Diagnostic info saved to crash_log.txt", 500

def get_missing_fields(obj):
    missing = []
    if isinstance(obj, Teacher):
        if not obj.department: missing.append("Department")
        if not obj.grade_levels: missing.append("Grade Levels")
        if not obj.subjects: missing.append("Subjects")
        if getattr(obj, 'max_hours_per_day', 0) <= 0: missing.append("Instructional Load")
    elif isinstance(obj, Classroom):
        if not obj.room_type: missing.append("Room Type")
        if not obj.building: missing.append("Building")
    elif isinstance(obj, Section):
        from models import Setting
        assign_later_setting = Setting.query.filter_by(key='assign_adviser_later').first()
        is_adviser_deferred = assign_later_setting and assign_later_setting.value.lower() == 'true'
        
        if not obj.name or str(obj.name).strip() == '' or str(obj.name).strip() == 'INVALID': missing.append("Name")
        if not obj.department or str(obj.department).strip() == '' or str(obj.department).strip() == 'UNKNOWN': missing.append("Department")
        if not obj.grade_level or str(obj.grade_level).strip() == '' or str(obj.grade_level).strip() == 'UNKNOWN': missing.append("Grade Level")
        
        if not obj.adviser_id and not is_adviser_deferred: 
            missing.append("Adviser")
            
        if not obj.room_id: missing.append("Room")
        if obj.department == 'SHS' and not obj.track: missing.append("Track")
    elif isinstance(obj, Subject):
        from models import Setting
        settings = {s.key: s.value for s in Setting.query.all()}
        
        is_special = getattr(obj, 'is_system', False) or getattr(obj, 'name', '') in [
            settings.get('jhs_special_extra_subject', 'Homeroom'), 
            settings.get('shs_special_extra_subject', 'Homeroom')
        ]
        
        if is_special:
            if not obj.department: 
                missing.append("Department")
            else:
                dept_code = obj.department.lower()
                spec_enabled = settings.get(f'{dept_code}_special_enabled') == 'yes'
                if not spec_enabled:
                    missing.append("Special Schedule Configuration")
                if not settings.get(f'{dept_code}_special_days'):
                    missing.append("Special Day Configuration")
                if not settings.get(f'{dept_code}_special_duration'):
                    missing.append("Special Duration Configuration")
        else:
            if not obj.department: missing.append("Department")
            if not obj.grade_level: missing.append("Grade Level")
            if obj.meetings_per_week is None: missing.append("Meetings Per Week")
            if not obj.duration_mins or obj.duration_mins <= 0: missing.append("Duration")
            
            # Track Requirement Rule
            if obj.department == 'SHS' and not obj.tracks:
                missing.append("Track")
                
            # Requires Lab Rule
            req_lab = getattr(obj, 'requires_lab', False)
            if isinstance(req_lab, str):
                req_lab = req_lab.strip().lower() in ['yes', 'true', '1']
            elif isinstance(req_lab, int):
                req_lab = bool(req_lab)
            
            if req_lab and not obj.lab_room_id:
                missing.append("Laboratory Configuration Required")
    return ", ".join(missing)
def detect_tle_enabled_grades():
    from models import Subject
    tle_subjects = Subject.query.filter_by(is_tle_specialization=True).all()
    active_grades = set()
    
    for sub in tle_subjects:
        sub_gl = str(sub.grade_level).upper().strip() if sub.grade_level else ""
        if not sub_gl: continue
        targets = [g.replace("GRADE", "").strip() for g in sub_gl.split(",") if g.strip()]
        
        if "ALL JHS" in sub_gl:
            targets.extend(["7", "8", "9", "10"])
        if "ALL SHS" in sub_gl:
            targets.extend(["11", "12"])
            
        for g in targets:
            if g.isdigit():
                active_grades.add(g)
                    
    return sorted(list(active_grades), key=lambda x: int(x))

def validate_dataset(phase='all'):
    from models import Subject, Section, Teacher, Classroom, Setting, TLEBatch, TLEBatchSection
    from collections import defaultdict
    
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    
    jhs_issues = []
    shs_issues = []
    
    teachers_list = Teacher.query.all()
    subjects_list = Subject.query.all()
    sections_list = Section.query.all()
    
    if phase == 'jhs':
        subjects_list = [s for s in subjects_list if s.department == 'JHS']
        sections_list = [s for s in sections_list if s.department == 'JHS']
    elif phase == 'shs':
        subjects_list = [s for s in subjects_list if s.department == 'SHS']
        sections_list = [s for s in sections_list if s.department == 'SHS']

    active_jhs_grades = set(str(s.grade_level).upper().replace('GRADE', '').strip() for s in sections_list if s.department == 'JHS')
    active_shs_grades = set(str(s.grade_level).upper().replace('GRADE', '').strip() for s in sections_list if s.department == 'SHS')

    issue_tpl = {
        'subject': 'System Configuration', 'section': 'Settings', 'grade': 'N/A', 'track': 'N/A',
        'type': 'Missing Configuration', 'level': 'FAILURE', 'confidence': 'A', 'confidence_label': 'Data Integrity',
        'hint': 'Please update the system settings.', 'suggestions': [], 'is_estimated': False, 'teacher': 'N/A'
    }

    if phase in ['all', 'jhs']:
        am_active = any(k.startswith('jhs_am_grade_') for k, v in settings_dict.items() if str(v).lower() in ['active', 'on'])
        pm_active = any(k.startswith('jhs_pm_grade_') for k, v in settings_dict.items() if str(v).lower() in ['active', 'on'])
        
        if not am_active and not pm_active:
            jhs_issues.append({**issue_tpl, 'department': 'JHS', 'block_reason': 'Missing JHS shift assignment'})
            
        jhs_start_missing = False
        jhs_end_missing = False
        if am_active or not pm_active:
            if not str(settings_dict.get('jhs_am_start', '')).strip(): jhs_start_missing = True
            if not str(settings_dict.get('jhs_am_end', '')).strip(): jhs_end_missing = True
        if pm_active:
            if not str(settings_dict.get('jhs_pm_start', '')).strip(): jhs_start_missing = True
            if not str(settings_dict.get('jhs_pm_end', '')).strip(): jhs_end_missing = True
            
        if jhs_start_missing: jhs_issues.append({**issue_tpl, 'department': 'JHS', 'block_reason': 'Missing JHS class start time'})
        if jhs_end_missing: jhs_issues.append({**issue_tpl, 'department': 'JHS', 'block_reason': 'Missing JHS class end time'})
        
        jhs_break_missing = False
        for g in active_jhs_grades:
            if not str(settings_dict.get(f'grade_{g}_break_start', '')).strip() or not str(settings_dict.get(f'grade_{g}_break_end', '')).strip():
                jhs_break_missing = True
                break
        if jhs_break_missing: jhs_issues.append({**issue_tpl, 'department': 'JHS', 'block_reason': 'Missing JHS break time'})

    if phase in ['all', 'shs']:
        if not str(settings_dict.get('shs_start', '')).strip(): shs_issues.append({**issue_tpl, 'department': 'SHS', 'block_reason': 'Missing SHS class start time'})
        if not str(settings_dict.get('shs_end', '')).strip(): shs_issues.append({**issue_tpl, 'department': 'SHS', 'block_reason': 'Missing SHS class end time'})
        
        shs_break_missing = False
        for g in active_shs_grades:
            if not str(settings_dict.get(f'grade_{g}_break_start', '')).strip() or not str(settings_dict.get(f'grade_{g}_break_end', '')).strip():
                shs_break_missing = True
                break
        if shs_break_missing: shs_issues.append({**issue_tpl, 'department': 'SHS', 'block_reason': 'Missing SHS break time'})
        
        if not str(settings_dict.get('shs_lunch_start', '')).strip() or not str(settings_dict.get('shs_lunch_end', '')).strip():
            shs_issues.append({**issue_tpl, 'department': 'SHS', 'block_reason': 'Missing SHS lunch break'})

    mapped_subjects_per_section = defaultdict(list)
    mapped_sections_per_subject = defaultdict(list)
    
    for sec in sections_list:
        for sub in subjects_list:
            if getattr(sub, 'is_system', False):
                continue
            if sec.department != sub.department:
                continue
                
            if sec.department == 'SHS':
                sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
                sub_track_str = ','.join([t.name for t in getattr(sub, 'tracks', [])]) if getattr(sub, 'tracks', None) else ''
                if sec_track_str and sub_track_str:
                    reqs = [t.strip().upper() for t in sec_track_str.split(",")]
                    targets = [t.strip().upper() for t in sub_track_str.split(",")]
                    if not any(r in targets for r in reqs):
                        continue
                        
            gl_match = False
            sub_gl = sub.grade_level
            sec_gl = str(sec.grade_level).upper().replace("GRADE", "").strip()
            if not sub_gl: 
                gl_match = True
            else:
                targets = [str(g).upper().replace("GRADE", "").strip() for g in str(sub_gl).split(",") if g.strip()]
                if "ALL JHS" in str(sub_gl).upper() and sec_gl in ["7", "8", "9", "10"]: gl_match = True
                elif "ALL SHS" in str(sub_gl).upper() and sec_gl in ["11", "12"]: gl_match = True
                elif any(sec_gl == t or (len(sec_gl) >= 1 and sec_gl in t) for t in targets): gl_match = True
                
            if gl_match:
                mapped_subjects_per_section[sec.id].append(sub)
                mapped_sections_per_subject[sub.id].append(sec)

    for s in subjects_list:
        if getattr(s, 'is_system', False):
            continue
            
        missing_fields = get_missing_fields(s)
        if missing_fields:
            issue = {
                'department': s.department,
                'subject': s.name,
                'section': 'N/A',
                'grade': str(s.grade_level) if s.grade_level else 'N/A',
                'track': ', '.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '',
                'type': 'Missing Grade Level Configuration' if missing_fields == 'Grade Level' else 'Incomplete Configuration',
                'level': 'FAILURE',
                'confidence': 'A',
                'confidence_label': 'Data Integrity',
                'hint': f"Missing Requirements: {missing_fields}",
                'suggestions': [],
                'block_reason': f"Subject is missing critical data: {missing_fields}",
                'is_estimated': False,
                'teacher': 'N/A'
            }
            if s.department == 'SHS': shs_issues.append(issue)
            else: jhs_issues.append(issue)

        s_name = s.name.strip().upper()
        has_teacher = False
        for t in teachers_list:
            if not getattr(t, 'subjects', None) or getattr(t, 'name', '').lower() == 'tba': continue
            t_subs = [x.strip().upper() for x in t.subjects.split(',')]
            if s_name in t_subs:
                if (s.department == 'All' or 
                    getattr(t, 'department', 'All') == 'All' or 
                    t.department == s.department or 
                    (s.department == 'SHS' and getattr(t, 'is_hybrid', False))):
                    has_teacher = True
                    break
        
        if not has_teacher:
            issue = {
                'department': s.department,
                'subject': s.name,
                'section': 'All Sections',
                'grade': str(s.grade_level) if s.grade_level else 'N/A',
                'track': ', '.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '',
                'type': 'Missing Teacher Configuration',
                'level': 'FAILURE',
                'confidence': 'A',
                'confidence_label': 'Data Integrity',
                'hint': 'No eligible teachers assigned in database.',
                'suggestions': [],
                'block_reason': f"No qualified teacher found in database for this subject.",
                'is_estimated': False,
                'teacher': 'N/A'
            }
            if s.department == 'SHS': shs_issues.append(issue)
            else: jhs_issues.append(issue)
            
        if getattr(s, 'requires_lab', False) and getattr(s, 'lab_room_id', None):
            lab_room = Classroom.query.get(s.lab_room_id)
            if lab_room is None:
                issue = {
                    'department': s.department,
                    'subject': s.name,
                    'section': 'N/A',
                    'grade': str(s.grade_level) if s.grade_level else 'N/A',
                    'track': ', '.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '',
                    'type': 'Invalid Lab Room Reference',
                    'level': 'FAILURE',
                    'confidence': 'A',
                    'confidence_label': 'Data Integrity',
                    'hint': 'Lab room assigned does not exist in database.',
                    'suggestions': [],
                    'block_reason': f"Missing Classroom ID {s.lab_room_id}",
                    'is_estimated': False,
                    'teacher': 'N/A'
                }
                if s.department == 'SHS': shs_issues.append(issue)
                else: jhs_issues.append(issue)
                
        if not mapped_sections_per_subject.get(s.id):
            issue = {
                'department': s.department,
                'subject': s.name,
                'section': 'None',
                'grade': str(s.grade_level) if s.grade_level else 'N/A',
                'track': ', '.join([t.name for t in getattr(s, 'tracks', [])]) if getattr(s, 'tracks', None) else '',
                'type': 'Orphan Subject',
                'level': 'WARNING',
                'confidence': 'A',
                'confidence_label': 'Data Integrity',
                'hint': 'Subject is not assigned to any existing section based on grade level and track.',
                'suggestions': [],
                'block_reason': f"No sections map to this subject.",
                'is_estimated': False,
                'teacher': 'N/A'
            }
            if s.department == 'SHS': shs_issues.append(issue)
            else: jhs_issues.append(issue)

    for s in sections_list:
        if getattr(s, 'room_id', None):
            room = Classroom.query.get(s.room_id)
            if room is None:
                issue = {
                    'department': s.department,
                    'subject': 'N/A',
                    'section': s.name,
                    'grade': str(s.grade_level) if s.grade_level else 'N/A',
                    'track': s.track.name if getattr(s, 'track', None) else '',
                    'type': 'Invalid Room Reference',
                    'level': 'FAILURE',
                    'confidence': 'A',
                    'confidence_label': 'Data Integrity',
                    'hint': 'Home room assigned does not exist in database.',
                    'suggestions': [],
                    'block_reason': f"Missing Classroom ID {s.room_id}",
                    'is_estimated': False,
                    'teacher': 'N/A'
                }
                if s.department == 'SHS': shs_issues.append(issue)
                else: jhs_issues.append(issue)
                
        if getattr(s, 'adviser_id', None):
            adviser = Teacher.query.get(s.adviser_id)
            if adviser is None:
                issue = {
                    'department': s.department,
                    'subject': 'N/A',
                    'section': s.name,
                    'grade': str(s.grade_level) if s.grade_level else 'N/A',
                    'track': s.track.name if getattr(s, 'track', None) else '',
                    'type': 'Invalid Adviser Reference',
                    'level': 'FAILURE',
                    'confidence': 'A',
                    'confidence_label': 'Data Integrity',
                    'hint': 'Adviser assigned does not exist in database.',
                    'suggestions': [],
                    'block_reason': f"Missing Teacher ID {s.adviser_id}",
                    'is_estimated': False,
                    'teacher': 'N/A'
                }
                if s.department == 'SHS': shs_issues.append(issue)
                else: jhs_issues.append(issue)
                
        if not mapped_subjects_per_section.get(s.id):
            issue = {
                'department': s.department,
                'subject': 'None',
                'section': s.name,
                'grade': str(s.grade_level) if s.grade_level else 'N/A',
                'track': s.track.name if getattr(s, 'track', None) else '',
                'type': 'Missing Subject Coverage',
                'level': 'WARNING',
                'confidence': 'A',
                'confidence_label': 'Data Integrity',
                'hint': 'Section has no subjects mapped to its grade level and track.',
                'suggestions': [],
                'block_reason': f"No subjects map to this section.",
                'is_estimated': False,
                'teacher': 'N/A'
            }
            if s.department == 'SHS': shs_issues.append(issue)
            else: jhs_issues.append(issue)

    # 4. TLE Batch Integrity Validation
    target_grades = detect_tle_enabled_grades()
    strict_tle = str(settings_dict.get('strict_tle_validation', 'false')).lower() == 'true'
    
    if target_grades:
        all_tle_batches = TLEBatch.query.all()
        all_tle_batch_sections = TLEBatchSection.query.all()
        assigned_section_ids = {bs.section_id for bs in all_tle_batch_sections}
        
        for grade in target_grades:
            grade_batches = [b for b in all_tle_batches if str(b.grade_level).upper().replace("GRADE ", "").strip() == grade]
            if not grade_batches:
                issue = {
                    'department': 'SHS' if grade in ['11', '12'] else 'JHS',
                    'subject': 'TLE Specialization',
                    'section': 'All Sections',
                    'grade': grade,
                    'track': '',
                    'type': 'Missing TLE Batch Configuration',
                    'level': 'FAILURE',
                    'confidence': 'A',
                    'confidence_label': 'Data Integrity',
                    'hint': f'No TLE batches configured for Grade {grade}.',
                    'suggestions': [],
                    'block_reason': f"No TLE batches configured for grade level",
                    'is_estimated': False,
                    'teacher': 'N/A'
                }
                if issue['department'] == 'SHS': shs_issues.append(issue)
                else: jhs_issues.append(issue)
                continue
                
            grade_sections = [s for s in sections_list if str(s.grade_level).upper().replace("GRADE ", "").strip() == grade]
            for sec in grade_sections:
                if sec.id not in assigned_section_ids:
                    issue = {
                        'department': sec.department,
                        'subject': 'TLE Specialization',
                        'section': sec.name,
                        'grade': grade,
                        'track': sec.track.name if getattr(sec, 'track', None) else '',
                        'type': 'Missing TLE Batch Assignment',
                        'level': 'FAILURE' if strict_tle else 'WARNING',
                        'confidence': 'A',
                        'confidence_label': 'Data Integrity',
                        'hint': f'Section {sec.name} is not assigned to any TLE batch.',
                        'suggestions': [],
                        'block_reason': "Section missing TLE batch assignment",
                        'is_estimated': False,
                        'teacher': 'N/A'
                    }
                    if sec.department == 'SHS': shs_issues.append(issue)
                    else: jhs_issues.append(issue)

    system_status = {
        'tle_validation': {
            'is_enabled': len(target_grades) > 0,
            'target_grades': target_grades,
            'strict_mode': strict_tle
        }
    }

    is_valid = not any(i['level'] == 'FAILURE' for i in jhs_issues + shs_issues)
    return is_valid, jhs_issues, shs_issues, system_status

def is_complete(obj):
    try:
        from models import Teacher, Classroom, Section, Subject
        if isinstance(obj, (Teacher, Classroom, Section, Subject)):
            return len(get_missing_fields(obj)) == 0
        return obj.data_status == 'Complete'
    except:
        return False

def update_completeness(obj):
    """Evaluates completeness and updates the object's data_status."""
    status = 'Complete' if is_complete(obj) else 'Incomplete'
    if hasattr(obj, 'data_status'):
        obj.data_status = status
    return status

# --- ACCESS CONTROL HELPERS ---
def current_user_department():
    if not current_user.is_authenticated:
        return 'ALL'
    if current_user.role == 'admin_jhs':
        return 'JHS'
    if current_user.role == 'admin_shs':
        return 'SHS'
    return 'ALL'

def can_access_department(dept):
    user_dept = current_user_department()
    if user_dept == 'ALL':
        return True
    if not dept:
        return True
    dept_upper = str(dept).upper()
    if dept_upper in ('BOTH', 'ALL'):
        return True
    return dept_upper == user_dept

def filter_queryset_by_department(query, model):
    user_dept = current_user_department()
    if user_dept == 'ALL':
        return query
    if hasattr(model, 'department'):
        return query.filter(db.or_(
            model.department == user_dept,
            model.department == 'Both',
            model.department == None,
            model.department == ''
        ))
    elif hasattr(model, 'building'):
        return query.filter(db.or_(
            model.building == user_dept,
            model.building == 'Both',
            model.building == None,
            model.building == ''
        ))
    return query

@app.context_processor
def inject_access_control():
    return dict(
        current_user_department=current_user_department,
        can_access_department=can_access_department
    )

# --- ROUTES ---

@app.route('/')
def index():
    return render_template('landing.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if current_user.role in ['admin', 'admin_jhs', 'admin_shs']:
            return redirect(url_for('admin_dashboard'))
        elif current_user.role == 'teacher':
            return redirect(url_for('teacher_dashboard'))
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        role = request.form.get('role')
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter((User.username == username) | (User.recovery_email == username)).first()
        if not user:
            flash("Account not found.")
            return redirect(url_for('login'))
            
        if not user.is_active:
            flash("This account is suspended or inactive.")
            return redirect(url_for('login'))
        if not is_debug_mode() and user.is_super_admin and user.locked_until and user.locked_until > datetime.now():
            session['recovery_username'] = user.username
            session['show_recovery_link'] = True
            flash("Too many failed attempts. Please use Forgot Password.", "error")
            return redirect(url_for('login'))
            
        pass_ok = check_password_hash(user.password, password)
        if role == 'admin':
            role_ok = user.role in ['admin', 'admin_jhs', 'admin_shs']
        else:
            role_ok = (user.role == role)
        
        if not pass_ok or not role_ok:
            if user.is_super_admin:
                user.failed_login_attempts += 1
                attempts_left = 3 - user.failed_login_attempts
                
                # Consistently trigger the recovery link after 3 attempts
                if attempts_left <= 0:
                    session['recovery_username'] = user.username
                    session['show_recovery_link'] = True
                    
                    if not is_debug_mode():
                        # Only apply the actual lockout if not in debug mode
                        if not user.locked_until or user.locked_until <= datetime.now():
                            user.locked_until = datetime.now() + timedelta(hours=24)
                    
                    db.session.commit()
                    log_msg = 'Account Locked (Multiple Failed Logins)' if not is_debug_mode() else 'Failed Login Attempt (Bypass Active)'
                    log_activity(user.username, user.role, log_msg, 'Authentication')
                    flash("Too many failed attempts. Please use Forgot Password.", "error")
                else:
                    db.session.commit()
                    log_activity(user.username, user.role, f'Failed Login Attempt ({user.failed_login_attempts}/3)', 'Authentication')
                    flash(f"Incorrect credentials. You have {attempts_left} attempt{'s' if attempts_left > 1 else ''} remaining.", "error")
                return redirect(url_for('login'))
            else:
                if not pass_ok and not role_ok:
                    flash("Invalid role and incorrect password.", "error")
                elif not pass_ok:
                    flash("Incorrect password. Please try again.", "error")
                elif not role_ok:
                    flash("Invalid role selected.", "error")
                return redirect(url_for('login'))
        
        if role == 'student':
            flash("Student authentication has been removed.")
            return redirect(url_for('login'))
            
        # Successful login: Reset attempts if super admin
        if user.is_super_admin:
            user.failed_login_attempts = 0
            user.locked_until = None
            db.session.commit()
        # Check if linked record still exists (Orphan Detection)
        exists = True
        if role == 'teacher':
            exists = Teacher.query.get(user.related_id) is not None
        
        if not exists:
            db.session.delete(user)
            db.session.commit()
            flash("Account not found or has been removed.")
            return redirect(url_for('login'))
            
        login_user(user)
        session.permanent = True
        session['last_activity'] = datetime.now().isoformat()
        log_activity(user.username, user.role, 'User Logged In', 'Authentication')

        if user.role in ['admin', 'admin_jhs', 'admin_shs']:
            return redirect(url_for('admin_dashboard'))
        elif user.role == 'teacher':
            return redirect(url_for('teacher_dashboard'))
    return render_template('login.html')

def is_debug_mode():
    # Explicit environment standardization using ENV = "development" | "production"
    # Secure by default: If ENV is not explicitly set to 'development', it defaults to 'production'.
    env_mode = os.environ.get('ENV', 'production').strip().lower()
    return env_mode == 'development'

def send_otp_email(recipient_email, otp):
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    
    smtp_server = os.environ.get('SMTP_SERVER', 'smtp.gmail.com')
    try:
        smtp_port = int(os.environ.get('SMTP_PORT', '587'))
    except ValueError:
        smtp_port = 587
        
    smtp_user = os.environ.get('SMTP_USER', '')
    smtp_password = os.environ.get('SMTP_PASSWORD', '').replace(' ', '')
    
    is_configured = (
        smtp_user and smtp_password and 
        smtp_user.strip() != '' and smtp_password.strip() != '' and 
        'your_gmail' not in smtp_user and 'your_gmail' not in smtp_password
    )
    
    if not is_configured:
        if is_debug_mode():
            print("\n" + "="*80)
            print(f"[DEVELOPMENT MOCK EMAIL]")
            print(f"To: {recipient_email}")
            print(f"Subject: Super Admin Account Recovery - Verification OTP")
            print(f"Body: Your 6-digit Verification OTP code is {otp}")
            print("="*80 + "\n")
            session['smtp_mode'] = 'development'
            return True
        else:
            print("[SMTP Error] Production Mode is active, but SMTP credentials are not configured in environment.")
            session['smtp_mode'] = 'production'
            return False
        
    session['smtp_mode'] = 'production'
    
    msg = MIMEMultipart()
    msg['From'] = smtp_user if smtp_user else "no-reply@amlhs.edu.ph"
    msg['To'] = recipient_email
    msg['Subject'] = "Super Admin Account Recovery - Verification OTP"
    
    body = f"""Hello,

You have requested password recovery for the Super Admin account of the Class Scheduling System.

Your 6-digit Verification OTP code is:

{otp}

This code is valid for 10 minutes. If you did not request this code, please secure your account immediately.

Sincerely,
Class Scheduling System Admin Service
"""
    msg.attach(MIMEText(body, 'plain'))
    
    try:
        if smtp_port == 465:
            server = smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=10)
        else:
            server = smtplib.SMTP(smtp_server, smtp_port, timeout=10)
            server.starttls()
            
        server.login(smtp_user, smtp_password)
        server.send_message(msg)
        server.quit()
        print(f"[SMTP Success] OTP email sent successfully to {recipient_email}.")
        return True
    except Exception as e:
        if is_debug_mode():
            print(f"[SMTP Error] Failed to send OTP email to {recipient_email}: {e}")
        else:
            print(f"[SMTP Error] Production email dispatch failed. Ensure App Password is correct.")
        return False

@app.route('/recover_account', methods=['GET', 'POST'])
def recover_account():
    username = session.get('recovery_username')
    step = 1
    
    if request.method == 'POST':
        action = request.form.get('action')
        form_username = request.form.get('username', '').strip()
        
        if action == 'step1':
            form_email = request.form.get('recovery_email', '').strip()
            user = User.query.filter_by(is_super_admin=True).first()
            
            # Use 'admin@amlhs.edu.ph' as fallback if DB field is empty
            expected_email = user.recovery_email if user and user.recovery_email else "admin@amlhs.edu.ph"
            
            if not user or form_email.lower() != expected_email.lower():
                flash("Incorrect registered email.", "error")
                return render_template('recover.html', step=1, smtp_error=False)
                
            session['recovery_username'] = user.username
            
            import random
            otp = f"{random.randint(100000, 999999)}"
            user.recovery_otp = otp
            user.recovery_otp_expiry = datetime.now() + timedelta(minutes=10)
            db.session.commit()
            
            # Real email sending
            if send_otp_email(expected_email, otp):
                if session.get('smtp_mode') == 'development':
                    flash("Development Mode: SMTP credentials are not configured in the .env file. The OTP has been printed to the server terminal console.", "info")
                else:
                    flash("A 6-digit OTP code has been securely sent to your registered email address.", "success")
                log_activity(user.username, user.role, 'Requested Account Recovery OTP', 'Authentication')
                return render_template('recover.html', step=2, username=user.username, smtp_mode=session.get('smtp_mode'), dev_otp=otp)
            else:
                if not is_debug_mode():
                    flash("Failed to send verification email. In Production Mode, a valid SMTP configuration (SMTP_USER/SMTP_PASSWORD) is strictly required.", "error")
                else:
                    flash("Failed to send verification email. Please verify SMTP_USER and SMTP_PASSWORD settings in the .env file and ensure TLS/SSL is allowed.", "error")
                return render_template('recover.html', step=1, smtp_error=True)
            
        elif action == 'step2':
            user = User.query.filter_by(username=form_username, is_super_admin=True).first()
            otp = request.form.get('otp', '').strip()
            
            if is_debug_mode() or (user and user.recovery_otp and user.recovery_otp == otp and user.recovery_otp_expiry > datetime.now()):
                session['recovery_otp_verified'] = True
                return render_template('recover.html', step=3, username=form_username)
            else:
                flash("Invalid or expired OTP.", "error")
                return render_template('recover.html', step=2, username=form_username, smtp_mode=session.get('smtp_mode'), dev_otp=user.recovery_otp if user else "")
                
        elif action == 'step3':
            if not session.get('recovery_otp_verified'):
                flash("Unauthorized access.", "error")
                return redirect(url_for('login'))
                
            user = User.query.filter_by(username=form_username, is_super_admin=True).first()
            new_password = request.form.get('new_password', '').strip()
            
            import re
            if len(new_password) < 8 or not re.search('[a-zA-Z]', new_password) or not re.search('[0-9]', new_password):
                flash('Password must be at least 8 characters and contain both letters and numbers.', 'error')
                return render_template('recover.html', step=3, username=form_username)
                
            user.password = generate_password_hash(new_password)
            user.password_updated_at = datetime.now()
            user.locked_until = None
            user.failed_login_attempts = 0
            user.recovery_otp = None
            user.recovery_otp_expiry = None
            db.session.commit()
            
            log_activity(user.username, user.role, 'Account Recovered & Password Reset via OTP', 'Authentication')
            session.pop('show_recovery_link', None)
            session.pop('recovery_otp_verified', None)
            flash("Your account has been successfully unlocked and your password has been reset. Please log in.", "success")
            return redirect(url_for('login'))
 
    return render_template('recover.html', step=1, username=username, smtp_error=False)

@app.route('/logout')
@login_required
def logout():
    log_activity(current_user.username, current_user.role, 'User Logged Out', 'Authentication')
    logout_user()
    session.pop('last_activity', None)
    return redirect(url_for('login'))

@app.route('/auto_logout')
def auto_logout():
    if current_user.is_authenticated:
        log_activity(current_user.username, current_user.role, 'Session Expired Logout', 'Authentication')
        logout_user()
        session.pop('last_activity', None)
        flash('Session Expired. Please log in again.', 'warning')
    return redirect(url_for('login'))


# --- TEMPORARY DIAGNOSTIC ROUTE ---
@app.route('/temp-diag-check-super')
@login_required
def temp_diag_check_super():
    from flask import jsonify
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return jsonify({"error": "Unauthorized access."}), 403
        
    user = User.query.filter_by(username='super').first()
    
    if not user:
        return jsonify({
            "exists": False,
            "message": "The 'super' username does not exist in the live database."
        })
        
    return jsonify({
        "exists": True,
        "username": user.username,
        "role": user.role,
        "is_super_admin": user.is_super_admin,
        "is_active": user.is_active
    })
# ----------------------------------

@app.route('/admin')
@login_required
def admin_dashboard():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return redirect(url_for('index'))
    # Fetch counts for the dashboard stats cards
    teachers = [t for t in filter_queryset_by_department(Teacher.query, Teacher).all() if t.name.lower() != 'tba']
    sections = filter_queryset_by_department(Section.query, Section).all()
    classrooms = filter_queryset_by_department(Classroom.query, Classroom).all()
    subjects = filter_queryset_by_department(Subject.query.filter_by(is_system=False), Subject).all()

    # Breakdown counts for Admin JHS / Admin SHS only.
    # Super Admin receives None for both, preserving existing single-total behaviour.
    classroom_own_count = None
    classroom_shared_count = None
    teacher_own_count = None
    teacher_shared_count = None
    if current_user.role in ('admin_jhs', 'admin_shs'):
        user_dept = 'JHS' if current_user.role == 'admin_jhs' else 'SHS'
        classroom_own_count    = sum(1 for c in classrooms if c.building == user_dept)
        classroom_shared_count = sum(1 for c in classrooms if c.building == 'Both')
        teacher_own_count      = sum(1 for t in teachers if t.department == user_dept and not getattr(t, 'is_hybrid', False))
        teacher_shared_count   = len({t.id for t in teachers if t.department == 'Both' or getattr(t, 'is_hybrid', False)})

    return render_template('admin_dashboard.html',
        teachers=teachers, sections=sections,
        classrooms=classrooms, subjects=subjects,
        classroom_own_count=classroom_own_count,
        classroom_shared_count=classroom_shared_count,
        teacher_own_count=teacher_own_count,
        teacher_shared_count=teacher_shared_count)




@app.route('/admin/update_recovery_email', methods=['POST'])
@login_required
def update_recovery_email():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs'] or not current_user.is_super_admin:
        flash("Unauthorized access.", "error")
        return redirect(url_for('admin_dashboard'))
        
    new_email = request.form.get('recovery_email', '').strip()
    
    if not new_email:
        flash("Email cannot be empty.", "error")
        return redirect(url_for('admin_change_password'))
        
    current_user.recovery_email = new_email
    db.session.commit()
    
    log_activity(current_user.username, current_user.role, f'Updated Recovery Email: {new_email}', 'Security')
    flash("Recovery email updated successfully.", "success")
    return redirect(url_for('admin_change_password'))

def get_teacher_handled_stats(teacher_ids=None):
    from models import TeacherAssignmentTarget, Schedule, ScheduleRun, Subject, Teacher
    from sqlalchemy import func
    
    target_sums = {}
    target_query = TeacherAssignmentTarget.query
    if teacher_ids:
        target_query = target_query.filter(TeacherAssignmentTarget.teacher_id.in_(teacher_ids))
    for tgt in target_query.all():
        if tgt.teacher_id:
            target_sums[tgt.teacher_id] = target_sums.get(tgt.teacher_id, 0) + (tgt.target_sections or 0)
            
    assigned_sums = {}
    active_runs = get_visible_schedule_runs()
    if active_runs:
        run_ids = [r.id for r in active_runs]
        
        # Get IDs of configured special subjects (e.g. Homeroom) to exclude them
        special_subject_ids = []
        from models import Setting
        for key in ['jhs_special_extra_subject', 'shs_special_extra_subject']:
            s_setting = Setting.query.filter_by(key=key).first()
            if s_setting and s_setting.value.strip():
                subs = Subject.query.filter(Subject.name.ilike(s_setting.value.strip()), Subject.is_system == True).all()
                special_subject_ids.extend([s.id for s in subs])
                
        results_query = db.session.query(
            Schedule.teacher_id,
            Schedule.subject_id,
            Schedule.section_id
        ).filter(
            Schedule.run_id.in_(run_ids),
            Schedule.section_id.isnot(None),
            Schedule.subject_id.isnot(None),
            Schedule.teacher_id.isnot(None)
        )
        if special_subject_ids:
            results_query = results_query.filter(Schedule.subject_id.notin_(special_subject_ids))
            
        if teacher_ids:
            results_query = results_query.filter(Schedule.teacher_id.in_(teacher_ids))
        results = results_query.distinct().all()
        
        for t_id, sub_id, sec_id in results:
            assigned_sums[t_id] = assigned_sums.get(t_id, 0) + 1

        # TLE Batch assignments: Count distinct (teacher_id, subject_id, batch_id)
        tle_query = db.session.query(
            Schedule.teacher_id,
            Schedule.subject_id,
            Schedule.batch_id
        ).filter(
            Schedule.run_id.in_(run_ids),
            Schedule.batch_id.isnot(None),
            Schedule.subject_id.isnot(None),
            Schedule.teacher_id.isnot(None)
        )
        if special_subject_ids:
            tle_query = tle_query.filter(Schedule.subject_id.notin_(special_subject_ids))
            
        if teacher_ids:
            tle_query = tle_query.filter(Schedule.teacher_id.in_(teacher_ids))
        tle_results = tle_query.distinct().all()
        
        for t_id, sub_id, batch_id in tle_results:
            assigned_sums[t_id] = assigned_sums.get(t_id, 0) + 1
            
    stats = {}
    if teacher_ids:
        ids_to_process = teacher_ids
    else:
        ids_to_process = [t.id for t in Teacher.query.all()]
        
    for t_id in ids_to_process:
        assigned = assigned_sums.get(t_id, 0)
        target = target_sums.get(t_id, 0)
        stats[t_id] = f"{assigned}/{target}"
    return stats

@app.route('/admin/teachers', methods=['GET', 'POST'])
@login_required
def admin_teachers():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    if request.method == 'POST':
        try:
            name = request.form.get('name', '').strip()
            department = request.form.get('department')
            
            if not can_access_department(department):
                error_msg = 'Unauthorized to add teachers for this department.'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': error_msg}), 403
                flash(error_msg, 'error')
                return redirect(url_for('admin_teachers'))
            
            # Duplicate prevention
            existing = Teacher.query.filter(Teacher.name.ilike(name)).first()
            if existing:
                error_msg = f'Error: Teacher "{name}" is already registered.'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': error_msg}), 400
                flash(error_msg, 'error')
                return redirect(url_for('admin_teachers'))
                
            grade_levels = ','.join([normalize_gl(g) for g in request.form.getlist('grade_levels')])
            max_hours = int(request.form.get('max_hours_per_day', 6))
            stay_window = int(request.form.get('stay_window_hours', 0))
            is_master = True if request.form.get('is_master') else False
            handle_sec_a = True if request.form.get('handle_sec_a') else False
            prioritize_section_a = True if (request.form.get('prioritize_section_a') and is_master) else False
            preferred_days = request.form.get('preferred_days', 'Mon-Fri')
            subjects = ','.join(request.form.getlist('subjects'))
            
            teacher = Teacher(
                name=name, department=department, grade_levels=grade_levels,
                max_hours_per_day=max_hours, stay_window_hours=stay_window,
                is_master=is_master, prioritize_section_a=prioritize_section_a,
                handle_sec_a=handle_sec_a, preferred_days=preferred_days, subjects=subjects
            )
            db.session.add(teacher)
            db.session.commit()
            
            # Sync TeacherGradeLevel
            for g in request.form.getlist('grade_levels'):
                gl = normalize_gl(g)
                if gl:
                    tgl = TeacherGradeLevel(teacher_id=teacher.id, grade_level=gl)
                    db.session.add(tgl)
            db.session.commit()
            
            # Sync TeacherAssignmentTarget
            for subj_name in request.form.getlist('subjects'):
                subj_name = subj_name.strip()
                if not subj_name: continue
                subj = Subject.query.filter(Subject.name.ilike(subj_name)).first()
                if subj:
                    t_val = request.form.get(f'target_sections_{subj.name}')
                    t_secs = int(t_val) if t_val and t_val.isdigit() else 0
                    db.session.add(TeacherAssignmentTarget(teacher_id=teacher.id, subject_id=subj.id, target_sections=t_secs))
            db.session.commit()
            
            # Auto-create User account for the teacher
            if not User.query.filter_by(username=name).first():
                user = User(username=name, password=generate_password_hash(get_default_password()), role='teacher', related_id=teacher.id)
                db.session.add(user)
                db.session.commit()
            
            update_completeness(teacher)
            db.session.commit()
            
            log_activity(current_user.username, current_user.role, f"Created Teacher Profile: {name}", "Teachers")
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                tgt_dict = {}
                for tgt in TeacherAssignmentTarget.query.filter_by(teacher_id=teacher.id).all():
                    if tgt.subject:
                        tgt_dict[tgt.subject.name] = tgt.target_sections
                teacher_targets = {teacher.id: tgt_dict} if tgt_dict else {}
                return jsonify({'success': True, 'msg': 'Teacher added!', 'row_html': render_template('partials/_teacher_row.html', t=teacher, teacher_loads={}, teacher_sections_count=get_teacher_handled_stats([teacher.id]), teacher_targets=teacher_targets), 'dept': department})
                
            flash(f'Teacher added successfully. Default password is {get_default_password()}')
            return redirect(url_for('admin_teachers'))
        except Exception as e:
            db.session.rollback()
            error_msg = f"Error adding teacher: {str(e)}"
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 500
            flash(error_msg, 'error')
            return redirect(url_for('admin_teachers'))
    
    # Ensure we have the latest data from the DB for recalculation
    db.session.expire_all()
    
    # Optimized Calculation of loads for "Undertime" detection
    teacher_loads = {}
    active_runs = get_visible_schedule_runs()
    if active_runs:
        from sqlalchemy import func
        run_ids = [r.id for r in active_runs]
        # Sum duration_mins from Subject entries linked via Schedule
        results = db.session.query(
            Schedule.teacher_id, 
            func.sum(Subject.duration_mins)
        ).join(Subject).filter(
            Schedule.run_id.in_(run_ids)
        ).group_by(Schedule.teacher_id).all()
        
        for t_id, total_mins in results:
            if t_id:
                teacher_loads[t_id] = int(total_mins)
                
        teacher_sections_count = get_teacher_handled_stats()
    else:
        teacher_sections_count = get_teacher_handled_stats()
    
    # The loads are already in hours and rounded from the query results loop above

    # Calculate school days from settings
    active_days_setting = Setting.query.filter_by(key='active_days').first()
    school_days = len(active_days_setting.value.split(',')) if active_days_setting and active_days_setting.value else 5

    # Standard Weekly Load from settings
    jhs_load_setting = Setting.query.filter_by(key='jhs_standard_weekly_load').first()
    jhs_standard_weekly_load = int(jhs_load_setting.value) if jhs_load_setting and jhs_load_setting.value else 1800
    
    shs_load_setting = Setting.query.filter_by(key='shs_standard_weekly_load').first()
    shs_standard_weekly_load = int(shs_load_setting.value) if shs_load_setting and shs_load_setting.value else 1800

    # Return teachers in raw database fetch order
    base_query = filter_queryset_by_department(Teacher.query, Teacher)
    teachers = [t for t in base_query.all() if t.name.lower() != 'tba']
    teachers.sort(key=lambda x: natural_sort_key(x.name))
    subjects_list = filter_queryset_by_department(Subject.query, Subject).filter_by(is_system=False).all()
    subjects_list.sort(key=lambda x: natural_sort_key(x.name))
    
    teacher_targets = {}
    for tgt in TeacherAssignmentTarget.query.all():
        if tgt.subject is None:
            continue
        if tgt.teacher_id not in teacher_targets:
            teacher_targets[tgt.teacher_id] = {}
        teacher_targets[tgt.teacher_id][tgt.subject.name] = tgt.target_sections
        
    return render_template('admin_teachers.html', 
                          teachers=teachers, 
                          subjects=subjects_list, 
                          teacher_loads=teacher_loads, 
                          teacher_sections_count=teacher_sections_count,
                          school_days=school_days,
                          jhs_standard_weekly_load=jhs_standard_weekly_load,
                          shs_standard_weekly_load=shs_standard_weekly_load,
                          teacher_targets=teacher_targets)

@app.route('/admin/import/<module>/preview', methods=['POST'])
@login_required
def admin_import_preview(module):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    
    text_data = request.form.get('text_data')
    file = request.files.get('file')
    raw_rows = []

    # --- SMART MAPPING CONFIGURATION ---
    smart_mappings = {
        'teachers': {
            'name': ['name', 'full name', 'teacher name', 'teacher', 'instructor'],
            'department': ['department', 'dept', 'level'],
            'max_hours_per_day': ['teaching load', 'max hours', 'max hours per day', 'hours', 'limit', 'max teaching load (minutes)'],
            'stay_window_hours': ['stay window', 'stay hours', 'school stay', 'stay hours per day', 'stay window (minutes)'],
            'grade_levels': ['grade levels', 'grades', 'handled grades'],
            'subjects': ['subjects', 'subject expertise', 'expertise', 'handled subjects'],
            'preferred_days': ['preferred days', 'availability', 'schedule', 'days'],
            'is_master': ['is master', 'master teacher', 'master'],
            'handle_sec_a': ['handle sec a', 'section a', 'sec a', 'priority sec a', 'prioritize section a'],
            'assignment_targets': ['assignment targets', 'assignment distribution targets', 'targets', 'assignment distribution']
        },
        'classrooms': {
            'name': ['room name', 'name', 'room', 'rm', 'rm name', 'classroom'],
            'room_type': ['room type', 'type', 'category'],
            'building': ['building', 'bldg', 'location', 'phase']
        },
        'sections': {
            'name': ['section name', 'name', 'section', 'sec name'],
            'department': ['dept', 'department', 'level'],
            'grade_level': ['grade', 'grade level', 'level', 'gr'],
            'track': ['track', 'strand'],
            'adviser_id': ['adviser', 'adviser name', 'teacher', 'assigned teacher'],
            'room_id': ['room', 'room name', 'assigned room', 'assigned home room', 'home room'],
            'is_section_a': ['is section a', 'section a', 'handle a', 'priority', 'is a?']
        },
        'subjects': {
            'name': ['subject name', 'name', 'subject', 'subj'],
            'department': ['dept', 'department', 'level'],
            'duration_mins': ['duration', 'mins', 'duration mins', 'time', 'length'],
            'requires_lab': ['requires lab', 'lab', 'needs lab', 'laboratory?'],
            'meetings_per_week': ['freq', 'frequency', 'meetings per week', 'sessions', 'meetings'],
            'grade_level': ['grade', 'grade level', 'level', 'gr', 'grades'],
            'track': ['track', 'strand'],
            'is_tle_specialization': ['is_tle_specialization', 'tle', 'tle specialization', 'is tle']
        }
    }

    def get_field_match(header, module_map):
        if pd.isna(header): return None
        # Clean header: lowercase and remove spaces, underscores, hyphens, and common punctuation
        def clean(s):
            return str(s).lower().strip().replace(' ', '').replace('_', '').replace('-', '').replace('?', '').replace('.', '')
        
        h_clean = clean(header)
        # Direct match check
        for field, aliases in module_map.items():
            if h_clean == clean(field):
                return field
            for alias in aliases:
                if h_clean == clean(alias):
                    return field
        return None

    if file and file.filename != '':
        try:
            if file.filename.endswith('.csv'):
                df = pd.read_csv(file)
            else:
                # Explicit engine for modern Excel files
                engine = 'openpyxl' if file.filename.endswith('.xlsx') else None
                # Restrict to only the first active sheet to prevent hidden/backup sheet multiplication
                df = pd.read_excel(file, sheet_name=0, engine=engine)
            
            # Remove empty rows and deduplicate identical rows at the source level
            df = df.dropna(how='all').drop_duplicates(keep='first')
            
            print(f"[Import Preview] Extracted {len(df)} unique rows from primary sheet.", flush=True)
            module_map = smart_mappings.get(module, {})
            
            # Map columns to internal keys
            col_to_field = {}
            print(f"[DEBUG IMPORT PREVIEW] Available columns: {df.columns.tolist()}")
            for col in df.columns:
                matched_field = get_field_match(col, module_map)
                if matched_field:
                    col_to_field[col] = matched_field
                    print(f"[DEBUG IMPORT PREVIEW] Mapped column '{col}' -> '{matched_field}'")
            
            final_data = []
            for _, row in df.iterrows():
                mapped_row = {field: row[col] for col, field in col_to_field.items() if not pd.isna(row[col])}
                name_val = str(mapped_row.get('name', '')).strip()
                if name_val in ['Sample Teacher', 'Sample Room', 'Sample Section', 'Sample Subject', '--- INSTRUCTIONS ---'] or name_val.startswith('>>>'):
                    continue
                final_data.append(mapped_row)
            raw_rows = final_data
        except Exception as e:
            return jsonify({'error': f'File parsing error: {str(e)}'}), 400
    elif text_data:
        # Automatic Separator Detection
        lines = [l.strip() for l in text_data.strip().split('\n') if l.strip()]
        if not lines: return jsonify({'data': []})
        
        # Check first line for best separator
        sample = lines[0]
        separator = '|'
        for s in ['\t', '|', ',', ';']:
            if s in sample:
                separator = s
                break

        for line in lines:
            parts = [p.strip() for p in line.split(separator)]
            if module == 'teachers':
                # Excel: Name, Department, Is Master, Max Teaching Load (minutes), Stay Window (minutes), Handle Sec A, Preferred Days, Subjects, Grade Levels, Assignment Targets
                row = {
                    'name': parts[0] if len(parts) > 0 and parts[0] else '',
                    'department': parts[1] if len(parts) > 1 and parts[1] else 'JHS',
                    'is_master': parts[2] if len(parts) > 2 and parts[2] else 'No',
                    'max_hours_per_day': parts[3] if len(parts) > 3 and parts[3] else '6',
                    'stay_window_hours': parts[4] if len(parts) > 4 and parts[4] else '0',
                    'handle_sec_a': parts[5] if len(parts) > 5 and parts[5] else 'No',
                    'preferred_days': parts[6] if len(parts) > 6 and parts[6] else 'Mon-Fri',
                    'subjects': parts[7] if len(parts) > 7 and parts[7] else '',
                    'grade_levels': parts[8] if len(parts) > 8 and parts[8] else '',
                    'assignment_targets': parts[9] if len(parts) > 9 and parts[9] else ''
                }
                if row['name']: raw_rows.append(row)
            elif module == 'classrooms':
                # Excel: Room Name, Building, Type
                row = {
                    'name': parts[0] if len(parts) > 0 and parts[0] else '',
                    'building': parts[1] if len(parts) > 1 and parts[1] else '',
                    'room_type': parts[2] if len(parts) > 2 and parts[2] else 'Room'
                }
                if row['name']: raw_rows.append(row)
            elif module == 'sections':
                # Excel: Section Name, Department, Grade Level, Track, Adviser, Room, Is Section A
                row = {
                    'name': parts[0] if len(parts) > 0 and parts[0] else '',
                    'department': parts[1] if len(parts) > 1 and parts[1] else 'JHS',
                    'grade_level': parts[2] if len(parts) > 2 and parts[2] else '',
                    'track': parts[3] if len(parts) > 3 and parts[3] else '',
                    'adviser_id': parts[4] if len(parts) > 4 and parts[4] else '',
                    'room_id': parts[5] if len(parts) > 5 and parts[5] else '',
                    'is_section_a': parts[6] if len(parts) > 6 and parts[6] else 'No'
                }
                if row['name']: raw_rows.append(row)
            elif module == 'subjects':
                # Excel: Subject Name, Department, Duration, Requires Lab, TLE Specialization, Meetings Per Week, Grade Level, Track
                row = {
                    'name': parts[0] if len(parts) > 0 and parts[0] else '',
                    'department': parts[1] if len(parts) > 1 and parts[1] else 'JHS',
                    'duration_mins': parts[2] if len(parts) > 2 and parts[2] else '',
                    'requires_lab': parts[3] if len(parts) > 3 and parts[3] else 'No',
                    'is_tle_specialization': parts[4] if len(parts) > 4 and parts[4] else 'No',
                    'meetings_per_week': parts[5] if len(parts) > 5 and parts[5] else '4',
                    'grade_level': parts[6] if len(parts) > 6 and parts[6] else '',
                    'track': parts[7] if len(parts) > 7 and parts[7] else ''
                }
                if row['name']: raw_rows.append(row)

    # Boolean and Numeric Normalization
    def to_bool(val):
        if pd.isna(val) or val is None: return False
        s = str(val).lower().strip()
        return s in ['yes', 'true', '1', 'y', 't']

    for row in raw_rows:
        row['_errors'] = []
        row['_missing_fields'] = []
        existing_obj = None
        
        # 1. First Pass: Identify Existing Object and Perform Basic Parsing
        if module == 'teachers':
            if row.get('name'):
                existing_obj = Teacher.query.filter(Teacher.name.ilike(str(row['name']).strip())).first()
            if row.get('department'):
                dept = str(row['department']).upper().strip()
                if 'BOTH' in dept or ('JHS' in dept and 'SHS' in dept): row['department'] = 'Both'
                elif 'SHS' in dept: row['department'] = 'SHS'
                elif 'JHS' in dept: row['department'] = 'JHS'

        elif module == 'classrooms':
            if row.get('name'):
                existing_obj = Classroom.query.filter(Classroom.name.ilike(str(row['name']).strip())).first()
            if row.get('building'):
                bldg = str(row['building']).strip().upper()
                if any(x in bldg for x in ['BOTH', 'JHS,SHS', 'JHS/SHS', 'JHS & SHS']):
                    row['building'] = 'Both'
                elif 'SHS' in bldg: row['building'] = 'SHS'
                elif 'JHS' in bldg: row['building'] = 'JHS'
            
        elif module == 'sections':
            if row.get('name'):
                s_name = str(row['name']).strip()
                existing_obj = Section.query.filter(Section.name.ilike(s_name)).first()
            if row.get('department'):
                dept = str(row['department']).upper().strip()
                if 'SHS' in dept: row['department'] = 'SHS'
                elif 'JHS' in dept: row['department'] = 'JHS'
                
            # Adviser and Room name lookup for preview
            a_name = row.get('adviser_id')
            r_name = row.get('room_id')
            row['_adviser_name'] = a_name
            row['_room_name'] = r_name
            
            if a_name:
                adviser = Teacher.query.filter_by(name=str(a_name).strip()).first()
                if not adviser: row['_missing_fields'].append(f'Adviser "{a_name}" not found')
            if r_name:
                room = Classroom.query.filter_by(name=str(r_name).strip()).first()
                if not room: row['_missing_fields'].append(f'Room "{r_name}" not found')
                
            track_val = str(row.get('track', '')).strip()
            if track_val:
                if not Track.query.filter(Track.name.ilike(track_val)).first():
                    row['_errors'].append(f'Invalid Track: "{track_val}" not found.')

        elif module == 'subjects':
            if row.get('name') and row.get('department'):
                s_name = str(row['name']).strip()
                s_dept = str(row['department']).strip().upper()
                # To match correctly, check what dept it would become
                if 'BOTH' in s_dept or ('JHS' in s_dept and 'SHS' in s_dept): check_dept = 'Both'
                elif 'SHS' in s_dept: check_dept = 'SHS'
                elif 'JHS' in s_dept: check_dept = 'JHS'
                else: check_dept = s_dept
                existing_obj = Subject.query.filter(Subject.name.ilike(s_name), Subject.department == check_dept).first()
                
            if row.get('department'):
                dept = str(row['department']).upper().strip()
                if 'BOTH' in dept or ('JHS' in dept and 'SHS' in dept): row['department'] = 'Both'
                elif 'SHS' in dept: row['department'] = 'SHS'
                elif 'JHS' in dept: row['department'] = 'JHS'
            
            # Grade Level Parsing
            if row.get('grade_level'):
                gl = str(row['grade_level']).strip().upper()
                if 'ALL JHS' in gl: row['grade_level'] = '7,8,9,10'
                elif 'ALL SHS' in gl: row['grade_level'] = '11,12'
                elif 'GRADE' in gl:
                    row['grade_level'] = gl.replace('GRADE', '').strip()
            
            # Track Parsing (Multiple values)
            track = str(row.get('track', '')).strip()
            if track:
                import re
                val = track.replace('[', '').replace(']', '').replace('"', '').replace("'", "")
                val = re.sub(r'[,;/]', ',', val)
                track_names = [t.strip().upper() for t in val.split(',') if t.strip()]
                row['track'] = ', '.join(track_names)
                
                for t_name in track_names:
                    if not Track.query.filter(Track.name.ilike(t_name)).first():
                        row['_errors'].append(f'Invalid Track: "{t_name}" not found.')

        # Boolean and Numeric Normalization (DO NOT default to False/empty if missing)
        for bool_field in ['is_master', 'requires_lab', 'is_section_a', 'handle_sec_a', 'is_tle_specialization']:
            if bool_field in row:
                val = row[bool_field]
                if pd.isna(val) or val is None or str(val).strip() == '':
                    del row[bool_field] # Remove it so it counts as missing
                else:
                    s = str(val).lower().strip()
                    if s in ['yes', 'true', '1', 'y', 't', 'on']:
                        row[bool_field] = True
                    elif s in ['no', 'false', '0', 'n', 'f', 'off']:
                        row[bool_field] = False
                    else:
                        row['_errors'].append(f'Invalid value for {bool_field}: "{val}". Must be Yes or No.')
                        del row[bool_field]
        
        # Numeric checks
        for num_field in ['max_hours_per_day', 'stay_window_hours', 'duration_mins', 'meetings_per_week']:
            if num_field in row and row[num_field]:
                try: 
                    row[num_field] = int(float(row[num_field]))
                    if num_field == 'meetings_per_week' and row[num_field] > 5:
                        row['_errors'].append(f'Warning: {row[num_field]} meetings/week exceeds recommended limit (5)')
                except: 
                    pass
        
        # Special case for Grade Level (keep as string if it's a range/list)
        if 'grade_level' in row and row['grade_level']:
            gl_val = str(row['grade_level']).strip()
            if gl_val.isdigit():
                row['grade_level'] = int(gl_val)
            else:
                row['grade_level'] = gl_val

        # 2. Require fields ONLY if it's a core identifier needed for uniqueness
        if module == 'teachers':
            if not row.get('name'): row['_errors'].append('Missing Teacher Name')
            if not row.get('department'): row['_missing_fields'].append('Missing Department')
            
        elif module == 'classrooms':
            if not row.get('name'): row['_errors'].append('Missing Room Name')
            if not row.get('room_type'): row['_missing_fields'].append('Missing Facility Type')
            if not row.get('building'): row['_missing_fields'].append('Missing Building')

        elif module == 'sections':
            if not row.get('name') or str(row.get('name')).strip() == '': row['_missing_fields'].append('Missing Section Name')
            if not row.get('department') or str(row.get('department')).strip() == '': row['_missing_fields'].append('Missing Department')
            if not row.get('grade_level') or str(row.get('grade_level')).strip() == '': row['_missing_fields'].append('Missing Grade Level')
            if not row.get('_adviser_name') or str(row.get('_adviser_name')).strip() == '': row['_missing_fields'].append('Missing Adviser')
            if not row.get('_room_name') or str(row.get('_room_name')).strip() == '': row['_missing_fields'].append('Missing Room')
            
            # Check if adviser is already assigned to another section
            if row.get('_adviser_name'):
                adv = Teacher.query.filter_by(name=str(row['_adviser_name']).strip()).first()
                if adv:
                    existing_sec = Section.query.filter_by(adviser_id=adv.id).first()
                    # It's an error if they are assigned to a DIFFERENT section (not this one)
                    if existing_sec and str(existing_sec.name).strip().lower() != str(row.get('name', '')).strip().lower():
                        status_str = 'Incomplete Section' if existing_sec.data_status == 'Incomplete' else 'Section'
                        row['_missing_fields'].append(f'Adviser "{adv.name}" is already assigned to {status_str} "{existing_sec.name}". Adviser will be unassigned.')

        if module == 'teachers':
            print(f"[DEBUG IMPORT PREVIEW] row assignment_targets: '{row.get('assignment_targets')}'")
            if row.get('assignment_targets'):
                targets_str = str(row['assignment_targets']).strip()
                if targets_str:
                    for t_item in targets_str.split(','):
                        t_item = t_item.strip()
                        if not t_item: continue
                        parts = t_item.split(':')
                        if len(parts) != 2:
                            row['_errors'].append(f"Invalid Assignment Target format '{t_item}'. Expected 'Subject:Count'.")
                        else:
                            subj_name = parts[0].strip()
                            t_secs = parts[1].strip()
                            if not t_secs.isdigit() or int(t_secs) <= 0:
                                row['_errors'].append(f"Invalid target sections '{t_secs}' for subject '{subj_name}'. Must be positive integer.")
                            else:
                                subj = Subject.query.filter(Subject.name.ilike(subj_name)).first()
                                if not subj:
                                    row['_errors'].append(f"Subject '{subj_name}' not found.")

        elif module == 'subjects':
            if not row.get('name'): row['_errors'].append('Missing Subject Name')
            if not row.get('department'): row['_missing_fields'].append('Missing Department')

        # RBAC Check
        rbac_dept = row.get('building') if module == 'classrooms' else row.get('department')
        if rbac_dept and not can_access_department(rbac_dept):
            row['_errors'].append(f"Unauthorized: You cannot import {rbac_dept} records.")

        # 3. Smart Merge Check
        row['_status'] = 'new'
        row['_updates'] = []
        row['_conflicts'] = []
        
        if existing_obj:
            row['_existing_id'] = existing_obj.id
            updates = []
            conflicts = []
            
            def is_empty(val):
                if val is None: return True
                if isinstance(val, str) and str(val).strip() == '': return True
                if isinstance(val, (int, float)) and val == 0: return True
                if isinstance(val, (list, tuple, dict)) and not val: return True
                return False

            for field, incoming_val in row.items():
                if field.startswith('_'): continue
                if not hasattr(existing_obj, field): continue
                if is_empty(incoming_val): continue
                
                existing_val = getattr(existing_obj, field)
                
                if is_empty(existing_val) or field == 'assignment_targets':
                    if field not in updates: updates.append(field)
                # We no longer check for conflicts here. differences on already populated fields are ignored.

            if updates:
                row['_status'] = 'update'
                row['_updates'] = updates
            else:
                row['_status'] = 'completed'
            
            row['_conflicts'] = []

        # Final Completeness Check
        # A row is allowed to proceed if there are no strict _errors.
        # _missing_fields will be handled during confirm to set data_status.
        row['_is_complete'] = len(row['_errors']) == 0

    return jsonify({'data': raw_rows})

@app.route('/admin/bulk_delete/<module>', methods=['POST'])
@login_required
def admin_bulk_delete(module):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        if request.is_json:
            return jsonify({'error': 'Unauthorized'}), 403
        return redirect(url_for('index'))
    
    # Support both JSON (AJAX) and Form Data (Standard Submit)
    if request.is_json:
        selected_ids = request.json.get('selected_ids', [])
    else:
        selected_ids = request.form.getlist('selected_ids')

    if not selected_ids:
        if request.is_json:
            return jsonify({'error': 'No records selected'}), 400
        flash("No records selected.")
        return redirect(url_for(f'admin_{module}'))
        
    success_ids = []
    errors = []
    
    try:
        for item_id in selected_ids:
            try:
                # Module-Specific Dependency Checks
                if module == 'teachers':
                    item = Teacher.query.get(item_id)
                    # Cascade remove from Sections (Adviser)
                    Section.query.filter_by(adviser_id=item_id).update({'adviser_id': None})
                    # Cascade remove schedules
                    Schedule.query.filter_by(teacher_id=item_id).delete()
                    # Cascade: Hard Delete User account
                    User.query.filter_by(role='teacher', related_id=item_id).delete()
                    db.session.delete(item)
                elif module == 'classrooms':
                    item = Classroom.query.get(item_id)
                    # Cascade remove from Sections (Home Room)
                    Section.query.filter_by(room_id=item_id).update({'room_id': None})
                    # Cascade remove schedules
                    Schedule.query.filter_by(room_id=item_id).delete()
                    db.session.delete(item)
                elif module == 'sections':
                    item = Section.query.get(item_id)
                    # Cascade remove schedules
                    Schedule.query.filter_by(section_id=item_id).delete()
                    # Cascade: Hard Delete User account
                    # User.query.filter_by(role='student', related_id=item_id).delete()
                    db.session.delete(item)
                elif module == 'subjects':
                    item = Subject.query.get(item_id)
                    # Cascade remove schedules
                    Schedule.query.filter_by(subject_id=item_id).delete()
                    # Check if assigned to Teachers
                    all_teachers = [t for t in Teacher.query.all() if t.name.lower() != 'tba']
                    assigned_teachers = [t.name for t in all_teachers if item.name in [s.strip() for s in str(t.subjects or '').split(',')]]
                    if assigned_teachers:
                        errors.append(f"Subject '{item.name}' is assigned to Teachers: {', '.join(assigned_teachers[:2])}...")
                        continue
                    db.session.delete(item)
                success_ids.append(item_id)
            except Exception as e:
                errors.append(f"Error deleting ID {item_id}: {str(e)}")
        
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        if request.is_json:
            return jsonify({'error': f"Database error: {str(e)}"}), 500
        flash(f"Database error: {str(e)}", "error")
        return redirect(url_for(f'admin_{module}'))
        
    if request.is_json:
        return jsonify({
            'success': True,
            'success_count': len(success_ids),
            'success_ids': success_ids,
            'errors': errors
        })
    
    if success_ids:
        flash(f"Successfully deleted {len(success_ids)} items.", "success")
    if errors:
        for err in errors: flash(err, "error")
    return redirect(url_for(f'admin_{module}'))

@app.route('/admin/import/<module>/confirm', methods=['POST'])
@login_required
def admin_import_confirm(module):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    
    data = request.json.get('data', [])
    inserted_count = 0
    updated_count = 0
    skipped_count = 0
    completed_count = 0
    incomplete_count = 0
    row_errors = []
    
    try:
        for idx, row in enumerate(data, start=1):
            status = row.get('_status', 'new')
            if status in ['duplicate', 'conflict', 'completed'] or not row.get('_is_complete', True):
                if status == 'completed':
                    completed_count += 1
                else:
                    skipped_count += 1
                    errs = ", ".join(row.get('_errors', [])) or "Skipped (incomplete or conflicted)"
                    row_errors.append(f"Row {idx} ({row.get('name', 'Unknown')}): {errs}")
                continue
            
            try:
                with db.session.begin_nested():
                    kwargs = {}
                    if module == 'teachers':
                        dept_val = str(row.get('department', '')).strip().upper()
                        if dept_val not in ['JHS', 'SHS', 'BOTH']:
                            dept_val = None
                            
                        def _parse_bool(val):
                            if val is None or str(val).strip() == '': return False
                            if isinstance(val, bool): return val
                            return str(val).strip().lower() in ['true', 'yes', 'on', '1']
                            
                        def _parse_pref_days(val):
                            if val is None or str(val).strip() == '': return 'Mon-Fri'
                            orig = str(val).strip()
                            v = orig.upper().replace(' ', '').replace(',', '')
                            if v in ['MWF']: return 'MWF'
                            if v in ['TTH']: return 'TTh'
                            return orig

                        kwargs = {
                            'name': str(row.get('name', '')).strip(),
                            'department': dept_val,
                            'max_hours_per_day': int(row.get('max_hours_per_day') or 6),
                            'stay_window_hours': int(row.get('stay_window_hours') or 0),
                            'grade_levels': str(row.get('grade_levels', '')).strip() or None,
                            'is_master': _parse_bool(row.get('is_master')),
                            'prioritize_section_a': _parse_bool(row.get('handle_sec_a')),
                            'handle_sec_a': _parse_bool(row.get('handle_sec_a')),
                            'preferred_days': _parse_pref_days(row.get('preferred_days')),
                            'subjects': str(row.get('subjects', '')).strip() or None
                        }
                    elif module == 'classrooms':
                        room_type_val = str(row.get('room_type', '')).strip() or None
                        bldg_val = str(row.get('building', '')).strip() or None
                        
                        kwargs = {
                            'name': str(row.get('name', '')).strip(),
                            'room_type': room_type_val,
                            'building': bldg_val
                        }
                    elif module == 'sections':
                        adviser_name = row.get('adviser_id')
                        room_name = row.get('room_id')
                        adviser = Teacher.query.filter_by(name=str(adviser_name).strip()).first() if adviser_name else None
                        room = Classroom.query.filter_by(name=str(room_name).strip()).first() if room_name else None
                        
                        dept_val = str(row.get('department', '')).strip().upper()
                        if dept_val not in ['JHS', 'SHS']:
                            dept_val = 'UNKNOWN'
                            
                        name_val = str(row.get('name', '')).strip()
                        if not name_val:
                            name_val = 'INVALID'
                            
                        # Ensure adviser is not assigned to ANOTHER section
                        if adviser:
                            existing_sec = Section.query.filter_by(adviser_id=adviser.id).first()
                            # It's fine if they are assigned to THIS section (in case of update)
                            if existing_sec and str(existing_sec.name).lower() != name_val.lower():
                                adviser = None # Prevent UNIQUE constraint failure
                            
                        gl_val = normalize_gl(str(row.get('grade_level', '')).strip())
                        if not gl_val:
                            gl_val = 'UNKNOWN'
                            
                        track_name = str(row.get('track', '')).strip()
                        track_obj = Track.query.filter(Track.name.ilike(track_name)).first() if track_name else None

                        kwargs = {
                            'name': name_val,
                            'department': dept_val,
                            'grade_level': gl_val,
                            'track_id': track_obj.id if track_obj else None,
                            'adviser_id': adviser.id if adviser else None,
                            'room_id': room.id if room else None,
                            'is_section_a': bool(row.get('is_section_a'))
                        }
                    elif module == 'subjects':
                        dept_val = str(row.get('department', '')).strip().upper()
                        if dept_val not in ['JHS', 'SHS']:
                            dept_val = None
                            
                        requires_lab = bool(row.get('requires_lab'))
                        
                        def _parse_int_or_none(v):
                            if v is None or str(v).strip() == '':
                                return None
                            try:
                                return int(float(str(v).strip()))
                            except ValueError:
                                return None
                                
                        meetings_per_week = _parse_int_or_none(row.get('meetings_per_week'))
                        lec_sessions = _parse_int_or_none(row.get('lecture_sessions'))
                        lab_sessions = _parse_int_or_none(row.get('lab_sessions'))
                        
                        if not requires_lab:
                            lec_sessions = meetings_per_week
                            lab_sessions = 0
                        else:
                            if lec_sessions is not None and lab_sessions is not None:
                                meetings_per_week = lec_sessions + lab_sessions
                            
                        track_str = str(row.get('track', '')).strip()
                        subject_tracks = []
                        if track_str:
                            t_names = [t.strip() for t in track_str.split(',') if t.strip()]
                            for t in t_names:
                                t_obj = Track.query.filter(Track.name.ilike(t)).first()
                                if t_obj: subject_tracks.append(t_obj)

                        kwargs = {
                            'name': str(row.get('name', '')).strip(),
                            'department': dept_val,
                            'duration_mins': int(row.get('duration_mins') or 0),
                            'meetings_per_week': meetings_per_week,
                            'requires_lab': requires_lab,
                            'lecture_sessions': lec_sessions,
                            'lab_sessions': lab_sessions,
                            'grade_level': normalize_gl(str(row.get('grade_level', '')).strip()) or None,
                            'is_tle_specialization': bool(row.get('is_tle_specialization'))
                        }
        
                    # Defensive RBAC re-validation
                    rbac_dept = kwargs.get('building') if module == 'classrooms' else kwargs.get('department')
                    if rbac_dept and not can_access_department(rbac_dept):
                        raise ValueError(f"Unauthorized: You cannot import {rbac_dept} records.")

                    def is_obj_complete(obj, mod):
                        return is_complete(obj)

                    if status == 'update':
                        existing_id = row.get('_existing_id')
                        updates = row.get('_updates', [])
                        if module == 'teachers': obj = Teacher.query.get(existing_id)
                        elif module == 'classrooms': obj = Classroom.query.get(existing_id)
                        elif module == 'sections': obj = Section.query.get(existing_id)
                        elif module == 'subjects': obj = Subject.query.get(existing_id)
                        
                        if obj:
                            old_status = obj.data_status
                            for field in updates:
                                if field == 'track' and module == 'sections':
                                    setattr(obj, 'track_id', kwargs.get('track_id'))
                                elif field in kwargs:
                                    setattr(obj, field, kwargs[field])
                                    
                            if module == 'subjects' and subject_tracks:
                                obj.tracks = subject_tracks
                            
                            new_status = 'Complete' if is_obj_complete(obj, module) else 'Incomplete'
                            obj.data_status = new_status
                            
                            db.session.flush()
                            if old_status == 'Incomplete' and new_status == 'Complete':
                                log_activity(current_user.username, current_user.role, f"{module.capitalize()[:-1]} {obj.name} status changed from Incomplete to Complete via import.", module.capitalize())
                                completed_count += 1
                            else:
                                log_activity(current_user.username, current_user.role, f"Smart Update: {obj.name} (Fields: {', '.join(updates)})", module.capitalize())
                            
                            if module == 'teachers' and 'assignment_targets' in updates:
                                TeacherAssignmentTarget.query.filter_by(teacher_id=obj.id).delete()
                                targets_str = str(row.get('assignment_targets', '')).strip()
                                print(f"[DEBUG IMPORT CONFIRM UPDATE] Processing targets_str: '{targets_str}' for teacher: {obj.name}")
                                if targets_str:
                                    for t_item in targets_str.split(','):
                                        t_item = t_item.strip()
                                        if not t_item: continue
                                        parts = t_item.split(':')
                                        if len(parts) == 2:
                                            subj_name = parts[0].strip()
                                            t_secs = parts[1].strip()
                                            if t_secs.isdigit():
                                                subj = Subject.query.filter(Subject.name.ilike(subj_name)).first()
                                                if subj:
                                                    print(f"[DEBUG IMPORT CONFIRM UPDATE] Adding target {subj.name} -> {t_secs} sections for {obj.name}")
                                                    db.session.add(TeacherAssignmentTarget(
                                                        teacher_id=obj.id,
                                                        subject_id=subj.id,
                                                        target_sections=int(t_secs)
                                                    ))
                            if new_status == 'Incomplete': incomplete_count += 1
                            updated_count += 1
                    else: # status == 'new'
                        if module == 'teachers': obj = Teacher(**kwargs)
                        elif module == 'classrooms': obj = Classroom(**kwargs)
                        elif module == 'sections': obj = Section(**kwargs)
                        elif module == 'subjects': 
                            obj = Subject(**kwargs)
                            if subject_tracks:
                                obj.tracks = subject_tracks
                        
                        db.session.add(obj)
                        db.session.flush() # Get ID
                        
                        # Set initial status
                        obj.data_status = 'Complete' if is_obj_complete(obj, module) else 'Incomplete'
                        db.session.flush()
                        
                        if module == 'teachers':
                            targets_str = str(row.get('assignment_targets', '')).strip()
                            print(f"[DEBUG IMPORT CONFIRM NEW] Processing targets_str: '{targets_str}' for teacher: {obj.name}")
                            if targets_str:
                                for t_item in targets_str.split(','):
                                    t_item = t_item.strip()
                                    if not t_item: continue
                                    parts = t_item.split(':')
                                    if len(parts) == 2:
                                        subj_name = parts[0].strip()
                                        t_secs = parts[1].strip()
                                        if t_secs.isdigit():
                                            subj = Subject.query.filter(Subject.name.ilike(subj_name)).first()
                                            if subj:
                                                print(f"[DEBUG IMPORT CONFIRM NEW] Adding target {subj.name} -> {t_secs} sections for {obj.name}")
                                                db.session.add(TeacherAssignmentTarget(
                                                    teacher_id=obj.id,
                                                    subject_id=subj.id,
                                                    target_sections=int(t_secs)
                                                ))

                            if not User.query.filter_by(username=obj.name).first():
                                user = User(username=obj.name, password=generate_password_hash(get_default_password()), role='teacher', related_id=obj.id)
                                db.session.add(user)
                                db.session.flush()
                        
                        if obj.data_status == 'Incomplete':
                            log_activity(current_user.username, current_user.role, f"Teacher {obj.name} created as Incomplete record." if module == 'teachers' else f"{module.capitalize()[:-1]} {obj.name} created as Incomplete record.", module.capitalize())
                            incomplete_count += 1
                        else:
                            log_activity(current_user.username, current_user.role, f"Imported {module.capitalize()[:-1]}: {obj.name}", module.capitalize())
                            completed_count += 1
                            
                        inserted_count += 1
            except Exception as e:
                # The nested transaction is automatically rolled back
                skipped_count += 1
                error_msg = str(e)
                if 'UNIQUE constraint failed' in error_msg:
                    error_msg = "Duplicate entry or already assigned"
                row_errors.append(f"Row {idx} ({row.get('name', 'Unknown')}): {error_msg}")
        
        db.session.commit()
        return jsonify({
            'success': True, 
            'count': inserted_count, 
            'inserted': inserted_count, 
            'updated': updated_count, 
            'skipped': skipped_count,
            'completed': completed_count,
            'incomplete': incomplete_count,
            'errors': row_errors
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@app.route('/admin/<module>/delete_all', methods=['POST'])
@login_required
def admin_delete_all(module):
    if (current_user.role != 'admin' or not current_user.is_super_admin): return jsonify({'error': 'Unauthorized'}), 403
    
    if scheduler_status.get('running'):
        return jsonify({'error': 'Cannot delete records while schedule generation is in progress.'}), 400
        
    data = request.get_json() or {}
    if data.get('confirmation') != 'DELETE ALL':
        return jsonify({'error': 'Invalid confirmation phrase.'}), 400
        
    try:
        count = 0
        if module == 'teachers':
            Section.query.update({'adviser_id': None})
            Schedule.query.filter(Schedule.teacher_id.isnot(None)).delete(synchronize_session=False)
            User.query.filter_by(role='teacher').delete(synchronize_session=False)
            TeacherAssignmentTarget.query.delete(synchronize_session=False)
            TeacherGradeLevel.query.delete(synchronize_session=False)
            count = Teacher.query.count()
            Teacher.query.delete(synchronize_session=False)
        elif module == 'classrooms':
            Section.query.update({'room_id': None})
            Schedule.query.filter(Schedule.room_id.isnot(None)).delete(synchronize_session=False)
            count = Classroom.query.count()
            Classroom.query.delete(synchronize_session=False)
        elif module == 'sections':
            Schedule.query.filter(Schedule.section_id.isnot(None)).delete(synchronize_session=False)
            count = Section.query.count()
            Section.query.delete(synchronize_session=False)
        elif module == 'subjects':
            db.session.execute(db.text('DELETE FROM subject_track'))
            Schedule.query.filter(Schedule.subject_id.isnot(None)).delete(synchronize_session=False)
            TeacherAssignmentTarget.query.filter(TeacherAssignmentTarget.subject_id.isnot(None)).delete(synchronize_session=False)
            count = Subject.query.count()
            Subject.query.delete(synchronize_session=False)
        else:
            return jsonify({'error': 'Unknown module.'}), 400
            
        db.session.commit()
        log_activity(current_user.username, current_user.role, f"{current_user.role.capitalize()} deleted all {count} {module.capitalize()} records.", module.capitalize())
        return jsonify({'success': True, 'msg': f'Successfully deleted all {count} {module} records.'})
    except Exception as e:
        db.session.rollback()
        # Log to crash_log.txt explicitly so we don't lose the traceback
        import traceback
        with open('crash_log.txt', 'a') as f:
            f.write(f"\n--- {datetime.now()} ---\n")
            f.write(f"Error in admin_delete_all for module {module}:\n")
            f.write(traceback.format_exc())
            f.write("-" * 20 + "\n")
        return jsonify({'error': str(e)}), 500

@app.route('/admin/teachers/delete/<int:id>')
@login_required
def delete_teacher(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    t = Teacher.query.get_or_404(id)
    if not can_access_department(t.department):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized to delete this teacher.'}), 403
        flash('Unauthorized to delete this teacher.', 'error')
        return redirect(url_for('admin_teachers'))
        
    # Cascade remove from Sections (Adviser)
    affected_sections = Section.query.filter_by(adviser_id=id).all()
    for s in affected_sections:
        s.adviser_id = None
        
    # Cascade remove schedules
    Schedule.query.filter_by(teacher_id=id).delete()
    # Cascade: Hard Delete User account
    User.query.filter_by(role='teacher', related_id=id).delete()
    t_name = t.name
    db.session.delete(t)
    
    # Recalculate section status
    for s in affected_sections:
        update_completeness(s)
        
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Deleted Teacher Profile: {t_name}", "Teachers")
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'msg': 'Teacher deleted.'})
    flash('Teacher deleted.')
    return redirect(url_for('admin_teachers'))

@app.route('/admin/teachers/edit/<int:id>', methods=['POST'])
@login_required
def edit_teacher(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    try:
        teacher = Teacher.query.get_or_404(id)
        if not can_access_department(teacher.department):
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': 'Unauthorized to edit this teacher.'}), 403
            flash('Unauthorized to edit this teacher.', 'error')
            return redirect(url_for('admin_teachers'))
            
        old_name = teacher.name
        name = request.form.get('name', '').strip()
        
        # Duplicate prevention (excluding self)
        existing = Teacher.query.filter(Teacher.name.ilike(name), Teacher.id != id).first()
        if existing:
            error_msg = f'Error: A teacher with the name "{name}" is already registered.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 400
            flash(error_msg, 'error')
            return redirect(url_for('admin_teachers'))

        teacher.name = name
        teacher.department = request.form.get('department')
        teacher.grade_levels = ','.join([normalize_gl(g) for g in request.form.getlist('grade_levels')])
        teacher.max_hours_per_day = int(request.form.get('max_hours_per_day', 6))
        teacher.stay_window_hours = int(request.form.get('stay_window_hours', 0))
        teacher.is_master = True if request.form.get('is_master') else False
        teacher.handle_sec_a = True if request.form.get('handle_sec_a') else False
        teacher.prioritize_section_a = True if (request.form.get('prioritize_section_a') and teacher.is_master) else False
        teacher.preferred_days = request.form.get('preferred_days', 'Mon-Fri')
        teacher.subjects = ','.join(request.form.getlist('subjects'))
        
        # Sync TeacherGradeLevel
        TeacherGradeLevel.query.filter_by(teacher_id=teacher.id).delete()
        for g in request.form.getlist('grade_levels'):
            gl = normalize_gl(g)
            if gl:
                tgl = TeacherGradeLevel(teacher_id=teacher.id, grade_level=gl)
                db.session.add(tgl)
        
        # Sync TeacherAssignmentTarget
        new_subject_names = [s.strip() for s in request.form.getlist('subjects') if s.strip()]
        existing_targets = TeacherAssignmentTarget.query.filter_by(teacher_id=teacher.id).all()
        existing_subject_names = []
        
        for tgt in existing_targets:
            if tgt.subject:
                if tgt.subject.name not in new_subject_names:
                    db.session.delete(tgt)
                else:
                    existing_subject_names.append(tgt.subject.name)
            else:
                db.session.delete(tgt)
                
        for subj_name in new_subject_names:
            if subj_name not in existing_subject_names:
                subj = Subject.query.filter(Subject.name.ilike(subj_name)).first()
                if subj:
                    t_val = request.form.get(f'target_sections_{subj.name}')
                    t_secs = int(t_val) if t_val and t_val.isdigit() else 0
                    db.session.add(TeacherAssignmentTarget(teacher_id=teacher.id, subject_id=subj.id, target_sections=t_secs))
            else:
                t_val = request.form.get(f'target_sections_{subj_name}')
                if t_val and t_val.isdigit():
                    tgt = next((t for t in existing_targets if t.subject and t.subject.name == subj_name), None)
                    if tgt:
                        tgt.target_sections = int(t_val)
        
        # Sync User account
        user = User.query.filter_by(username=old_name, role='teacher', related_id=teacher.id).first()
        if user:
            user.username = teacher.name
            
        update_completeness(teacher)
        db.session.commit()
        log_activity(current_user.username, current_user.role, f"Edited Teacher Profile: {teacher.name}", "Teachers")
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            tgt_dict = {}
            for tgt in TeacherAssignmentTarget.query.filter_by(teacher_id=teacher.id).all():
                if tgt.subject:
                    tgt_dict[tgt.subject.name] = tgt.target_sections
            teacher_targets = {teacher.id: tgt_dict} if tgt_dict else {}
            return jsonify({
                'success': True, 
                'message': 'Teacher updated.',
                'row_html': render_template('partials/_teacher_row.html', t=teacher, teacher_loads={}, teacher_sections_count=get_teacher_handled_stats([teacher.id]), teacher_targets=teacher_targets)
            })
            
        flash('Teacher updated.')
        return redirect(url_for('admin_teachers'))
    except Exception as e:
        db.session.rollback()
        error_msg = f'Error updating teacher: {str(e)}'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': error_msg}), 500
        flash(error_msg, 'error')
        return redirect(url_for('admin_teachers'))

def get_unified_teacher_load(teacher_id, active_run_id=None):
    from models import Schedule, ScheduleRun, Section, Setting
    if not active_run_id:
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if not active_run: return {'total_mins': 0, 'days': {}, 'subjects': set()}
        active_run_id = active_run.id
        
    # 1. Normal Schedule Load
    schedules = Schedule.query.filter_by(run_id=active_run_id, teacher_id=teacher_id).all()
    
    load = {'total_mins': 0, 'days': {}, 'subjects': set()}
    for s in schedules:
        day = s.day_of_week
        if day not in load['days']: load['days'][day] = 0
        if s.subject: load['subjects'].add(s.subject.name)
        sm = time_to_min(s.start_time)
        em = time_to_min(s.end_time)
        load['days'][day] += (em - sm)
        
    
            
    # Calculate total
    for day, mins in load['days'].items():
        load['total_mins'] += mins
        
    return load

def validate_adviser_capacity(teacher, department):
    from models import Setting
    dept = department.lower()
    sp_enabled = Setting.query.filter_by(key=f'{dept}_special_enabled').first()
    if not sp_enabled or sp_enabled.value != 'yes':
        return True, ""
        
    dur_setting = Setting.query.filter_by(key=f'{dept}_special_duration').first()
    dur = int(dur_setting.value) if dur_setting and dur_setting.value else 40
    
    days_setting = Setting.query.filter_by(key=f'{dept}_special_days').first()
    days = days_setting.value.split(',') if days_setting and days_setting.value else ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    
    hr_weekly_mins = dur * len([d for d in days if d.strip()])
    
    current_load = get_unified_teacher_load(teacher.id)
    total_expected_mins = current_load['total_mins'] + hr_weekly_mins
    
    max_weekly_mins = getattr(teacher, 'max_hours_per_day', 360) * 5
    
    if total_expected_mins > max_weekly_mins:
        return False, "Weekly load exceeded"
        
    from models import Section, ScheduleRun, Schedule
    # Find the section that is currently being updated in edit_section
    # Since edit_section assigns adviser_id before calling this, we can query it directly
    section = Section.query.filter_by(adviser_id=teacher.id).first()
    
    if section:
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if active_run:
            # 1. Get Homeroom schedule blocks for this section
            hr_blocks = Schedule.query.filter(
                Schedule.run_id == active_run.id,
                Schedule.section_id == section.id,
                Schedule.subject.has(name='Homeroom')
            ).all()
            
            if hr_blocks:
                # 2. Get the teacher's existing schedule
                teacher_sched = Schedule.query.filter(
                    Schedule.run_id == active_run.id,
                    Schedule.teacher_id == teacher.id
                ).all()
                
                # Exclude the homeroom blocks themselves if they are already assigned (should not happen if just assigning now, but safe to exclude)
                hr_ids = {b.id for b in hr_blocks}
                teacher_sched = [s for s in teacher_sched if s.id not in hr_ids]
                
                # 3. Add Daily Load Constraint
                max_daily_mins = getattr(teacher, 'max_hours_per_day', 360)
                
                daily_loads = {}
                for s in teacher_sched:
                    sm, em = time_to_min(s.start_time), time_to_min(s.end_time)
                    day = s.day_of_week
                    daily_loads[day] = daily_loads.get(day, 0) + (em - sm)
                    
                hr_daily_loads = {}
                for h in hr_blocks:
                    sm, em = time_to_min(h.start_time), time_to_min(h.end_time)
                    day = h.day_of_week
                    hr_daily_loads[day] = hr_daily_loads.get(day, 0) + (em - sm)
                    
                for day, hr_mins in hr_daily_loads.items():
                    if daily_loads.get(day, 0) + hr_mins > max_daily_mins:
                        return False, f"Daily load exceeded (Day: {day.capitalize()})"
                        
                # 4. Add Slot Conflict Detection
                for h in hr_blocks:
                    h_start, h_end = time_to_min(h.start_time), time_to_min(h.end_time)
                    for s in teacher_sched:
                        if s.day_of_week == h.day_of_week:
                            s_start, s_end = time_to_min(s.start_time), time_to_min(s.end_time)
                            # Overlap check
                            if max(h_start, s_start) < min(h_end, s_end):
                                return False, f"Time slot conflict detected (Day: {h.day_of_week.capitalize()}, Time: {h.start_time}–{h.end_time})"

    return True, ""

@app.route('/admin/teachers/load_analyzer', methods=['GET'])
@login_required
def load_analyzer():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    
    active_runs = get_visible_schedule_runs()
    
    # Load all assignment targets efficiently
    from models import TeacherAssignmentTarget
    all_targets = TeacherAssignmentTarget.query.all()
    target_map = {}
    for tgt in all_targets:
        if tgt.subject:
            if tgt.teacher_id not in target_map:
                target_map[tgt.teacher_id] = {}
            target_map[tgt.teacher_id][tgt.subject.name] = tgt.target_sections
            
    schedules = get_all_active_schedules([r.id for r in active_runs]) if active_runs else []
    jhs_schedules = [s for s in schedules if s.section and s.section.department == 'JHS']
    
    # 2. Add Parallel Batch Schedule Extraction (Additive only)
    tle_schedules = [s for s in schedules if s.batch_id is not None]
    
    # 3. Build Separate TLE Load Map
    tle_loads = {}
    for s in tle_schedules:
        tid = s.teacher_id
        if tid not in tle_loads:
            tle_loads[tid] = {'total_mins': 0, 'days': {}, 'subjects': set()}
        day = s.day_of_week
        if day not in tle_loads[tid]['days']:
            tle_loads[tid]['days'][day] = 0
        
        if s.subject:
            tle_loads[tid]['subjects'].add(s.subject.name)
        
        sm = time_to_min(s.start_time)
        em = time_to_min(s.end_time)
        duration_mins = em - sm
        tle_loads[tid]['days'][day] += duration_mins
    
    teacher_loads = {}
    for s in jhs_schedules:
        # 5. Prevent Double Counting: if batch_id exists → use TLE path only (skip here)
        if s.batch_id is not None:
            continue
            
        tid = s.teacher_id
        if tid not in teacher_loads:
            teacher_loads[tid] = {'total_mins': 0, 'days': {}, 'subjects': set()}
        day = s.day_of_week
        if day not in teacher_loads[tid]['days']:
            teacher_loads[tid]['days'][day] = 0
        
        if s.subject:
            teacher_loads[tid]['subjects'].add(s.subject.name)
        
        sm = time_to_min(s.start_time)
        em = time_to_min(s.end_time)
        duration_mins = em - sm
        teacher_loads[tid]['days'][day] += duration_mins
        
    # 4. Safe Merge Layer (NO OVERRIDE)
    for tid, tdata in tle_loads.items():
        if tid not in teacher_loads:
            teacher_loads[tid] = {'total_mins': 0, 'days': {}, 'subjects': set()}
        
        for day, mins in tdata['days'].items():
            if day not in teacher_loads[tid]['days']:
                teacher_loads[tid]['days'][day] = 0
            teacher_loads[tid]['days'][day] += mins
            
        teacher_loads[tid]['subjects'].update(tdata['subjects'])
        
    shs_subjects = Subject.query.filter_by(department='SHS').all()
    shs_subject_names = [s.name for s in shs_subjects]
    
    teachers = Teacher.query.filter(Teacher.department.in_(['JHS', 'Both'])).all()
    results = []
    
    active_run = active_runs[0] if active_runs else None
    
    for t in teachers:
        t_data = get_unified_teacher_load(t.id, active_run.id if active_run else None)
        if not t_data or t_data['total_mins'] == 0:
            total_mins = 0
            days_used = 0
            avg_daily_mins = 0
        else:
            total_mins = t_data['total_mins']
            days_used = len(t_data['days'])
            avg_daily_mins = total_mins / days_used if days_used > 0 else 0
            
        max_daily_mins = t.max_hours_per_day
        remaining_daily = max_daily_mins - avg_daily_mins
        
        if not active_run:
            status = 'Hybrid (Extended)' if getattr(t, 'is_hybrid', False) else 'No Active Schedule'
            remaining_daily_val = 'N/A'
            load_warning = None
        else:
            status = 'Underloaded' if remaining_daily >= 120 else 'Fully Loaded'
            if getattr(t, 'is_hybrid', False):
                status = 'Hybrid (Extended)'
            remaining_daily_val = int(remaining_daily)
            
        subjects_taught = list(t_data['subjects']) if t_data and 'subjects' in t_data else []
        subjects_str = ", ".join(sorted(subjects_taught)) if subjects_taught else "No current assignment"
        
        assigned_shs_subject = getattr(t, 'assigned_shs_subject', None)
        
        qual_subs = [s.strip() for s in t.subjects.split(',')] if t.subjects else []
        if assigned_shs_subject and assigned_shs_subject not in qual_subs:
            qual_subs.append(assigned_shs_subject)
        qualified_subjects_str = ", ".join(qual_subs) if qual_subs else "No subjects"
        
        # Recommendations
        # Only recommend if confidence is High (> 15 hours free/week) and not near capacity.
        recommended_subjects = []
        rem_hours = remaining_daily * 5 / 60.0 # Approximate weekly free hours
        if rem_hours >= 15:
            for sub in shs_subjects:
                from constraints import is_subject_qualified
                if is_subject_qualified(t, sub.name):
                    recommended_subjects.append(sub.name)
                    
        # Load Risk Warning
        load_warning = None
        if not active_run:
            pass # load_warning already None
        elif remaining_daily < 0:
            load_warning = "Overloaded"
        elif remaining_daily < 60: # Less than 1 hour free per day
            load_warning = "Near Capacity"
            
        results.append({
            'id': t.id,
            'name': t.name,
            'department': t.department,
            'subjects_taught': subjects_str,
            'qualified_subjects': qualified_subjects_str,
            'assigned_shs_subject': assigned_shs_subject,
            'recommended_subjects': recommended_subjects,
            'load_warning': load_warning,
            'is_hybrid': getattr(t, 'is_hybrid', False),
            'max_daily_hours': t.max_hours_per_day,
            'avg_daily_mins': int(avg_daily_mins),
            'remaining_daily_mins': remaining_daily_val,
            'status': status,
            'targets': target_map.get(t.id, {})
        })
        
    # Sort by Remaining Capacity (Highest to Lowest)
    results.sort(key=lambda x: x['remaining_daily_mins'] if isinstance(x['remaining_daily_mins'], (int, float)) else -9999, reverse=True)
    return jsonify({
        'success': True, 
        'data': results,
        'shs_subjects': shs_subject_names
    })

@app.route('/admin/teachers/shs_staffing_recommendations', methods=['GET'])
@login_required
def shs_staffing_recommendations():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    
    # 1. Gather active schedules for load calculation (Global View needed)
    active_runs = get_visible_schedule_runs()
    schedules = get_all_active_schedules([r.id for r in active_runs]) if active_runs else []
    
    teacher_loads = {}
    shs_teacher_loads = {}
    for s in schedules:
        tid = s.teacher_id
        sm = time_to_min(s.start_time)
        em = time_to_min(s.end_time)
        dur = em - sm
        
        if s.section and s.section.department == 'JHS':
            if tid not in teacher_loads:
                teacher_loads[tid] = {'total_mins': 0, 'sessions': 0, 't_busy': collections.defaultdict(set)}
            teacher_loads[tid]['total_mins'] += dur
            teacher_loads[tid]['sessions'] += 1
            teacher_loads[tid]['t_busy'][s.day_of_week].update(range(sm, em, 5))
        elif s.section and s.section.department == 'SHS':
            if tid not in shs_teacher_loads:
                shs_teacher_loads[tid] = 0
            shs_teacher_loads[tid] += dur

    # 2. Calculate SHS Demand (Minutes needed per subject)
    shs_sections = Section.query.filter_by(department='SHS').all()
    shs_subjects = Subject.query.filter_by(department='SHS').all()
    
    from constraints import gl_match, track_match, is_subject_qualified, get_teacher_remaining_weekly_capacity, is_teacher_eligible_for_shs

    demand_map = {} # subject_id -> {'subject': obj, 'mins': 0, 'sections_count': 0}
    for sec in shs_sections:
        for sub in shs_subjects:
            sec_track_str = sec.track.name if sec.track else ''
            sub_track_str = ','.join([t.name for t in sub.tracks]) if sub.tracks else ''
            if gl_match(sec.grade_level, sub.grade_level) and track_match(sec_track_str, sub_track_str):
                if sub.id not in demand_map:
                    demand_map[sub.id] = {'subject': sub, 'mins': 0, 'sections_count': 0}
                demand_map[sub.id]['mins'] += sub.duration_mins * sub.meetings_per_week
                demand_map[sub.id]['sections_count'] += 1

    # 3. Calculate SHS Supply & Identify Shortages
    from constraints import is_teacher_schedulable
    
    active_teacher_user_ids = {
        u.related_id for u in User.query.filter_by(role='teacher', is_active=True).all()
        if u.related_id is not None
    }
    all_teachers = [t for t in Teacher.query.all() if is_teacher_schedulable(t, active_teacher_user_ids)]
    
    shortages = []
    for sub_id, req in demand_map.items():
        sub = req['subject']
        sub_name = sub.name.upper().strip()
        
        # Find eligible SHS supply
        shs_supply_mins = 0
        eligible_shs_teachers = []
        for t in all_teachers:
            if is_subject_qualified(t, sub.name):
                t_busy_map = teacher_loads.get(t.id, {}).get('t_busy', {})
                remaining_cap = get_teacher_remaining_weekly_capacity(t, t_busy_map)
                
                if is_teacher_eligible_for_shs(t, sub.name, sub.grade_level):
                    if t.department in ['SHS', 'Both']:
                        eligible_shs_teachers.append(t)
                        shs_supply_mins += remaining_cap
                    elif getattr(t, 'is_hybrid', False):
                        # If hybrid, they only count towards resolving the shortage if they are actually SCHEDULED for SHS
                        if shs_teacher_loads.get(t.id, 0) > 0:
                            eligible_shs_teachers.append(t)
                            shs_supply_mins += remaining_cap
        
        is_zero_eligible = len(eligible_shs_teachers) == 0
        deficit = req['mins'] - shs_supply_mins
        
        if is_zero_eligible or deficit > 0:
            shortages.append({
                'subject': sub,
                'demand_mins': req['mins'],
                'supply_mins': shs_supply_mins,
                'deficit': deficit,
                'sections_count': req['sections_count'],
                'is_zero_eligible': is_zero_eligible
            })

    # 4. Match Candidates for each Shortage
    recommendations = []
    for short in shortages:
        sub = short['subject']
        
        candidates = []
        for t in all_teachers:
            if t.department == 'JHS':
                # Subject Match?
                if is_subject_qualified(t, sub.name):
                    load_data = teacher_loads.get(t.id, {'total_mins': 0, 'sessions': 0, 't_busy': {}})
                    remaining_mins = get_teacher_remaining_weekly_capacity(t, load_data['t_busy'])
                    
                    if remaining_mins >= (sub.duration_mins * sub.meetings_per_week):
                        # If already hybrid but not scheduled yet, status is Approved.
                        status = 'Approved' if getattr(t, 'is_hybrid', False) else 'Recommended'
                        
                        # Confidence Score Calculation
                        rem_hours = remaining_mins / 60.0
                        if rem_hours > 15:
                            conf = 'High'
                            score = 3
                            why = f"Excellent capacity ({rem_hours:.1f}h free/wk), low JHS conflict risk."
                        elif rem_hours > 8:
                            conf = 'Medium'
                            score = 2
                            why = f"Good capacity ({rem_hours:.1f}h free/wk), manageable workload."
                        else:
                            conf = 'Low'
                            score = 1
                            why = f"Limited capacity ({rem_hours:.1f}h free/wk), high conflict risk."
                            
                        candidates.append({
                            'teacher_id': t.id,
                            'name': t.name,
                            'remaining_hours': round(rem_hours, 1),
                            'confidence': conf,
                            'score': score,
                            'why': why,
                            'status': status,
                            'jhs_sessions': load_data['sessions']
                        })
        
        # Sort: Approved first, then by score
        candidates.sort(key=lambda x: (1 if x['status'] == 'Approved' else 0, x['score'], x['remaining_hours']), reverse=True)
        
        recommendations.append({
            'subject_id': sub.id,
            'subject_name': sub.name,
            'grade_level': sub.grade_level,
            'track': ','.join([t.name for t in sub.tracks]) if sub.tracks else '',
            'deficit_hours': round(short['deficit'] / 60.0, 1) if short['deficit'] > 0 else 0,
            'is_critical': short['is_zero_eligible'],
            'sections_affected': short['sections_count'],
            'candidates': candidates
        })

    recommendations.sort(key=lambda x: (0 if x['is_critical'] else 1, -x['deficit_hours']))

    return jsonify({'success': True, 'data': recommendations})
@app.route('/admin/teachers/reallocate_load', methods=['POST'])
@login_required
def reallocate_load():
    if current_user.role not in ['admin', 'admin_jhs']: return jsonify({'error': 'Unauthorized'}), 403
    
    data = request.get_json()
    if not data or 'teacher_id' not in data or 'is_hybrid' not in data:
        return jsonify({'success': False, 'error': 'Invalid payload.'})
        
    teacher = Teacher.query.get(data['teacher_id'])
    if not teacher:
        return jsonify({'success': False, 'error': 'Teacher not found.'})
        
    teacher.is_hybrid = bool(data['is_hybrid'])
    db.session.commit()
    
    status_text = "Enabled" if teacher.is_hybrid else "Disabled"
    log_activity(current_user.username, current_user.role, f"{status_text} SHS Extension for {teacher.name}", "Teachers")
    
    return jsonify({'success': True, 'message': f'SHS successfully {status_text.lower()} for {teacher.name}.'})

@app.route('/admin/teachers/assign_shs_subject', methods=['POST'])
@login_required
def assign_shs_subject():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    
    data = request.get_json()
    if not data or 'teacher_id' not in data:
        return jsonify({'success': False, 'error': 'Invalid payload.'})
        
    teacher = Teacher.query.get(data['teacher_id'])
    if not teacher:
        return jsonify({'success': False, 'error': 'Teacher not found.'})
        
    old_shs_sub = teacher.assigned_shs_subject
    new_shs_sub = data.get('subject_name', '').strip()
    target_sections_val = data.get('target_sections')
    
    from models import TeacherAssignmentTarget, Subject
    
    # Keep normal teacher subjects in sync for diagnostics and UI
    curr_subs = [s.strip() for s in teacher.subjects.split(',')] if teacher.subjects else []
    if old_shs_sub and old_shs_sub in curr_subs:
        curr_subs.remove(old_shs_sub)
    
    if new_shs_sub:
        teacher.assigned_shs_subject = new_shs_sub
        if new_shs_sub not in curr_subs:
            curr_subs.append(new_shs_sub)
            
        # Handle target assignment
        if target_sections_val is not None and str(target_sections_val).strip() != '':
            subj = Subject.query.filter(Subject.name.ilike(new_shs_sub)).first()
            if subj:
                tgt = TeacherAssignmentTarget.query.filter_by(teacher_id=teacher.id, subject_id=subj.id).first()
                if tgt:
                    tgt.target_sections = int(target_sections_val)
                else:
                    db.session.add(TeacherAssignmentTarget(teacher_id=teacher.id, subject_id=subj.id, target_sections=int(target_sections_val)))
        else:
            # If target_sections is cleared/empty, delete the target for this subject
            subj = Subject.query.filter(Subject.name.ilike(new_shs_sub)).first()
            if subj:
                TeacherAssignmentTarget.query.filter_by(teacher_id=teacher.id, subject_id=subj.id).delete()
    else:
        teacher.assigned_shs_subject = None
        
    teacher.subjects = ','.join(curr_subs) if curr_subs else ''
    db.session.commit()
    
    action = f"Assigned SHS Subject {new_shs_sub}" if new_shs_sub else "Cleared SHS Subject"
    if target_sections_val is not None and str(target_sections_val).strip() != '':
        action += f" with Target: {target_sections_val}"
        
    log_activity(current_user.username, current_user.role, f"{action} for {teacher.name}", "Teachers")
    
    return jsonify({'success': True, 'message': f'Successfully updated SHS subject for {teacher.name}.'})

@app.route('/admin/teachers/bulk_assign_shs_subject', methods=['POST'])
@login_required
def bulk_assign_shs_subject():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    
    data = request.get_json()
    if not data or 'teacher_ids' not in data:
        return jsonify({'success': False, 'error': 'Invalid payload.'})
        
    t_ids = data['teacher_ids']
    new_shs_sub = data.get('subject_name', '').strip()
    
    try:
        teachers = Teacher.query.filter(Teacher.id.in_(t_ids)).all()
        for teacher in teachers:
            if new_shs_sub:
                teacher.assigned_shs_subject = new_shs_sub
            else:
                teacher.assigned_shs_subject = None
            
        db.session.commit()
        
        action = f"Bulk Assigned SHS Subject {new_shs_sub}" if new_shs_sub else "Bulk Cleared SHS Subject"
        log_activity(current_user.username, current_user.role, f"{action} for {len(teachers)} teachers", "Teachers")
        return jsonify({'success': True, 'message': f'Successfully updated SHS subject for {len(teachers)} teachers.'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)})

@app.route('/admin/teachers/bulk_reallocate_load', methods=['POST'])
@login_required
def bulk_reallocate_load():
    if current_user.role not in ['admin', 'admin_jhs']: return jsonify({'error': 'Unauthorized'}), 403
    
    data = request.get_json()
    if not data or 'teacher_ids' not in data or 'is_hybrid' not in data:
        return jsonify({'success': False, 'error': 'Invalid payload.'})
        
    t_ids = data['teacher_ids']
    is_hybrid = bool(data['is_hybrid'])
    
    try:
        teachers = Teacher.query.filter(Teacher.id.in_(t_ids)).all()
        for t in teachers:
            t.is_hybrid = is_hybrid
            
        db.session.commit()
        
        status_text = "Enabled" if is_hybrid else "Disabled"
        log_activity(current_user.username, current_user.role, f"Bulk {status_text} SHS Extension for {len(teachers)} teachers", "Teachers")
        
        return jsonify({'success': True, 'message': f'SHS successfully {status_text.lower()} for {len(teachers)} teachers.'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/admin/teachers/reset_shs_allocation', methods=['POST'])
@login_required
def reset_shs_allocation():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    
    try:
        teachers = Teacher.query.all()
        for teacher in teachers:
            # ONLY wipe SHS subjects from JHS teachers who were temporarily given them via SHS Panel
            if teacher.department != 'JHS':
                continue
                
            teacher.is_hybrid = False
            teacher.assigned_shs_subject = None
            
        db.session.commit()
        
        log_activity(current_user.username, current_user.role, "Reset SHS Panel allocations for all teachers", "Teachers")
        return jsonify({'success': True, 'message': 'SHS allocations successfully reset to baseline.'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)})

@app.route('/admin/classrooms', methods=['GET', 'POST'])
@login_required
def admin_classrooms():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    if request.method == 'POST':
        try:
            name = request.form.get('name', '').strip()
            
            # Duplicate prevention
            existing = Classroom.query.filter(Classroom.name.ilike(name)).first()
            if existing:
                error_msg = f'Error: Room "{name}" already exists.'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': error_msg}), 400
                flash(error_msg, 'error')
                return redirect(url_for('admin_classrooms'))
    
            room_type = request.form.get('room_type')
            building = request.form.get('building')
            
            if not can_access_department(building):
                error_msg = 'Unauthorized to add classrooms for this building/department.'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': error_msg}), 403
                flash(error_msg, 'error')
                return redirect(url_for('admin_classrooms'))
                
            room = Classroom(name=name, room_type=room_type, building=building)
            db.session.add(room)
            db.session.commit()
            
            update_completeness(room)
            db.session.commit()
            
            log_activity(current_user.username, current_user.role, f"Created Classroom: {name}", "Classrooms")
            
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': True, 'msg': 'Classroom added!', 'row_html': render_template('partials/_classroom_row.html', c=room), 'bldg': building})
                
            flash('Classroom added.')
            return redirect(url_for('admin_classrooms'))
        except Exception as e:
            db.session.rollback()
            error_msg = f"Error adding classroom: {str(e)}"
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 500
            flash(error_msg, 'error')
            return redirect(url_for('admin_classrooms'))
    # Sort classrooms by department, building, name
    base_query = filter_queryset_by_department(Classroom.query, Classroom)
    classrooms = base_query.all()
    classrooms.sort(key=lambda x: (str(x.building or ""), natural_sort_key(x.name)))
    return render_template('admin_classrooms.html', classrooms=classrooms)

@app.route('/admin/classrooms/delete/<int:id>')
@login_required
def delete_classroom(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    c = Classroom.query.get_or_404(id)
    if not can_access_department(c.building):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized to delete this classroom.'}), 403
        flash('Unauthorized to delete this classroom.', 'error')
        return redirect(url_for('admin_classrooms'))
    # Cascade remove from Sections (Home Room)
    affected_sections = Section.query.filter_by(room_id=id).all()
    for s in affected_sections:
        s.room_id = None
        
    # Cascade remove from Subjects (Lab Room)
    affected_subjects = Subject.query.filter_by(lab_room_id=id).all()
    for sub in affected_subjects:
        sub.lab_room_id = None
        
    # Cascade remove schedules
    Schedule.query.filter_by(room_id=id).delete()
    db.session.delete(c)
    
    # Recalculate status
    for s in affected_sections:
        update_completeness(s)
    for sub in affected_subjects:
        update_completeness(sub)
        
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Deleted Classroom ID: {id}", "Classrooms")
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'msg': 'Classroom deleted.'})
    flash('Classroom deleted.')
    return redirect(url_for('admin_classrooms'))

@app.route('/admin/classrooms/edit/<int:id>', methods=['POST'])
@login_required
def edit_classroom(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    try:
        room = Classroom.query.get_or_404(id)
        if not can_access_department(room.building):
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': 'Unauthorized.'}), 403
            flash('Unauthorized to edit this classroom.', 'error')
            return redirect(url_for('admin_classrooms'))

        name = request.form.get('name', '').strip()
        
        # Duplicate prevention (excluding self)
        existing = Classroom.query.filter(Classroom.name.ilike(name), Classroom.id != id).first()
        if existing:
            error_msg = f'Error: Room "{name}" already exists.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 400
            flash(error_msg, 'error')
            return redirect(url_for('admin_classrooms'))

        room.name = name
        room.room_type = request.form.get('room_type')
        room.building = request.form.get('building')
        
        update_completeness(room)
        db.session.commit()
        
        log_activity(current_user.username, current_user.role, f"Edited Classroom: {name}", "Classrooms")
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True, 
                'msg': 'Classroom updated!',
                'row_html': render_template('partials/_classroom_row.html', c=room)
            })
            
        flash('Classroom updated.')
        return redirect(url_for('admin_classrooms'))
    except Exception as e:
        db.session.rollback()
        error_msg = f'Error updating room: {str(e)}'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': error_msg}), 500
        flash(error_msg, 'error')
        return redirect(url_for('admin_classrooms'))

@app.route('/admin/sections', methods=['GET', 'POST'])
@login_required
def admin_sections():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    if request.method == 'POST':
        name = request.form.get('name')
        department = request.form.get('department', '').strip().upper()
        if department not in ['JHS', 'SHS']:
            department = None
            
        if not can_access_department(department):
            error_msg = 'Unauthorized to add sections for this department.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 403
            flash(error_msg, 'error')
            return redirect(url_for('admin_sections'))
            
        grade_level = normalize_gl(request.form.get('grade_level'))
        # Combined Track logic
        track = request.form.get('track_select')
        
        adviser_id = request.form.get('adviser_id')
        room_id = request.form.get('room_id')
        
        is_section_a = True if request.form.get('is_section_a') else False
        
        # Robust ID parsing
        adviser_id = int(adviser_id) if (adviser_id and adviser_id.strip() and adviser_id.lower() != 'none') else None
        room_id = int(room_id) if (room_id and room_id.strip() and room_id.lower() != 'none') else None

        # Enforce naming convention: Name_Grade
        if f"_{grade_level}" not in name:
            name = f"{name}_{grade_level}"
            
        # Duplicate prevention (Case-insensitive name check)
        existing = Section.query.filter(Section.name.ilike(name)).first()
        if existing:
            error_msg = f'Error: Section "{name}" already exists.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 400
            flash(error_msg, 'error')
            return redirect(url_for('admin_sections'))

        try:
            # Shift validation for room assignment
            if room_id:
                settings_dict = {s.key: s.value for s in Setting.query.all()}
                inc_shift = get_section_shift(department, grade_level, settings_dict)
                is_valid, v_msg = validate_room_assignment(int(room_id), None, inc_shift, settings_dict)
                if not is_valid:
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return jsonify({'success': False, 'error': v_msg}), 400
                    flash(v_msg, 'error')
                    return redirect(url_for('admin_sections'))

            if adviser_id:
                existing_adv = Section.query.filter_by(adviser_id=adviser_id).first()
                if existing_adv:
                    if existing_adv.data_status == 'Incomplete':
                        error_msg = f'Adviser is currently assigned to Incomplete Section "{existing_adv.name}". Please resolve manually.'
                    else:
                        error_msg = f'Error: Teacher already assigned as adviser to Section "{existing_adv.name}".'
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return jsonify({'success': False, 'error': error_msg}), 400
                    flash(error_msg, 'error')
                    return redirect(url_for('admin_sections'))
                    
                teacher = Teacher.query.get(adviser_id)
                if teacher and teacher.department != 'Both' and teacher.department != department:
                    error_msg = f'Error: Teacher {teacher.name} is a {teacher.department} teacher and cannot be assigned to a {department} section.'
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return jsonify({'success': False, 'error': error_msg}), 400
                    flash(error_msg, 'error')
                    return redirect(url_for('admin_sections'))
                    
                is_valid_cap, cap_msg = validate_adviser_capacity(teacher, department)
                if not is_valid_cap:
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return jsonify({'success': False, 'error': cap_msg}), 400
                    flash(cap_msg, 'error')
                    return redirect(url_for('admin_sections'))

            track_id = int(track) if (track and track != 'none' and track.isdigit()) else None
            section = Section(name=name, department=department, grade_level=grade_level, track_id=track_id, adviser_id=adviser_id, room_id=room_id, is_section_a=is_section_a)
            db.session.add(section)
            db.session.flush()
            update_completeness(section)
            db.session.commit()
            
            log_activity(current_user.username, current_user.role, f"Created Section: {name}", "Sections")
            
            # Auto-create User account for the section (Deprecated/Removed)
            # if not User.query.filter_by(username=name).first():
            #     user = User(username=name, password=generate_password_hash(get_default_password()), role='student', related_id=section.id)
            #     db.session.add(user)
            #     db.session.commit()
                
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({
                    'success': True, 
                    'msg': 'Section added!', 
                    'row_html': render_template('partials/_section_row.html', s=section), 
                    'dept': department
                })
                
        except Exception as e:
            db.session.rollback()
            err_msg = f"Error adding section: {str(e)}"
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': err_msg}), 500
            flash(err_msg, 'error')
            return redirect(url_for('admin_sections'))
            
        # Custom track insertion removed, only predefined tracks are allowed.
            
        flash(f'Section added. Default password is {get_default_password()}')
        return redirect(url_for('admin_sections'))
        
    sections = filter_queryset_by_department(Section.query, Section).all()
    teachers = [t for t in filter_queryset_by_department(Teacher.query, Teacher).all() if t.name.lower() != 'tba']
    
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    grade_shift_map = {str(g): get_section_shift('JHS', g, settings_dict) for g in [7, 8, 9, 10]}
    grade_shift_map['11'] = 'FULL_DAY'
    grade_shift_map['12'] = 'FULL_DAY'
    
    classrooms = filter_queryset_by_department(Classroom.query, Classroom).all()
    for c in classrooms:
        c.occupying_shifts = list(set([get_section_shift(s.department, s.grade_level, settings_dict) for s in c.home_sections]))

    # Sort sections by department (JHS first), grade level, and name
    sections = filter_queryset_by_department(Section.query, Section).all()
    sections.sort(key=lambda x: (str(x.department or ""), natural_sort_key(x.grade_level), natural_sort_key(x.name)))
    tracks = Track.query.order_by(Track.name).all()
    assigned_advisers = [s.adviser_id for s in sections if s.adviser_id]
    unknown_sections = [s for s in sections if s.department not in ['JHS', 'SHS']]
    return render_template('admin_sections.html', sections=sections, unknown_sections=unknown_sections, teachers=teachers, classrooms=classrooms, tracks=tracks, grade_shift_map=grade_shift_map, assigned_advisers=assigned_advisers)

@app.route('/admin/sections/delete/<int:id>')
@login_required
def delete_section(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    s = Section.query.get_or_404(id)
    if not can_access_department(s.department):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized.'}), 403
        flash('Unauthorized to delete this section.', 'error')
        return redirect(url_for('admin_sections'))

    # Cascade remove schedules
    Schedule.query.filter_by(section_id=id).delete()
    # Cascade remove TLEBatchSection maps
    from models import TLEBatchSection
    TLEBatchSection.query.filter_by(section_id=id).delete()
    # Cascade: Hard Delete User account
    # User.query.filter_by(role='student', related_id=id).delete()
    db.session.delete(s)
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Deleted Section ID: {id}", "Sections")
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'msg': 'Section deleted.'})
    flash('Section deleted.')
    return redirect(url_for('admin_sections'))

@app.route('/admin/manage_tracks')
@login_required
def manage_tracks():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    tracks = Track.query.order_by(Track.name).all()
    return render_template('admin_manage_tracks.html', tracks=tracks)

@app.route('/admin/tracks/add', methods=['POST'])
@login_required
def admin_track_add():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    new_track = request.form.get('new_track', '').strip()
    
    if not new_track:
        flash('Track name cannot be empty.', 'error')
        return redirect(url_for('admin_sections'))
        
    existing_track = Track.query.filter(Track.name.ilike(new_track)).first()
    if not existing_track:
        t = Track(name=new_track)
        db.session.add(t)
        db.session.commit()
        log_activity(current_user.username, current_user.role, f"Added Track: {new_track}", "Sections")
        
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        all_tracks = [t.name for t in Track.query.order_by(Track.name).all()]
        return jsonify({'success': True, 'msg': f'Track "{new_track}" added!', 'tracks': all_tracks})
        
    return redirect(url_for('admin_sections'))

@app.route('/admin/tracks/edit/<int:track_id>', methods=['POST'])
@login_required
def admin_track_edit(track_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    new_track_name = request.form.get('new_track', '').strip()
    
    if not new_track_name:
        flash('New track name cannot be empty.')
        return redirect(url_for('admin_sections'))
        
    track = Track.query.get_or_404(track_id)
    old_track_name = track.name
    
    existing = Track.query.filter(Track.name.ilike(new_track_name), Track.id != track_id).first()
    if existing:
        flash('Track name already exists.', 'error')
        return redirect(url_for('manage_tracks'))
        
    track.name = new_track_name
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Renamed Track: {old_track_name} to {new_track_name}", "Sections")
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        all_tracks = [t.name for t in Track.query.order_by(Track.name).all()]
        return jsonify({'success': True, 'msg': f'Track "{old_track_name}" renamed to "{new_track_name}"', 'tracks': all_tracks})
        
    flash(f'Track "{old_track}" renamed to "{new_track}". All related records updated.')
    return redirect(url_for('admin_sections'))

@app.route('/admin/tracks/delete/<int:track_id>', methods=['POST'])
@login_required
def admin_track_delete(track_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized access'}), 403
        return redirect(url_for('index'))
    
    track = Track.query.get_or_404(track_id)
    track_name = track.name
    
    try:
        # Pre-fetch dependencies to recalculate status
        affected_sections = Section.query.filter_by(track_id=track_id).all()
        affected_subjects = list(track.subjects)
        
        db.session.delete(track)
        
        for s in affected_sections:
            update_completeness(s)
        for sub in affected_subjects:
            update_completeness(sub)
            
        db.session.commit()
        log_activity(current_user.username, current_user.role, f"Deleted Track: {track_name}", "Sections")
    
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            all_tracks = [t.name for t in Track.query.order_by(Track.name).all()]
            return jsonify({'success': True, 'msg': f'Track "{track_name}" deleted successfully', 'tracks': all_tracks})
    
        flash(f'Track "{track_name}" deleted. All related records cleared.')
        return redirect(url_for('admin_sections'))
        
    except Exception as e:
        db.session.rollback()
        print(f"Error deleting track {track_id}: {e}")
        err_msg = 'Cannot delete track because it is assigned to sections or subjects.' if 'FOREIGN KEY constraint failed' in str(e) or 'IntegrityError' in str(type(e).__name__) else 'Database error occurred during deletion.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': err_msg}), 500
        flash(err_msg, 'error')
        return redirect(url_for('admin_sections'))

@app.route('/admin/tracks/delete_all', methods=['POST'])
@login_required
def admin_track_delete_all():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized access'}), 403
        return redirect(url_for('index'))
    
    try:
        # Constraint check handled by SQLAlchemy foreign keys!
        # Because we didn't specify cascade delete, deleting a Track that has sections/subjects will throw an IntegrityError.
        Track.query.delete()
        db.session.commit()
        log_activity(current_user.username, current_user.role, "Deleted All Tracks", "Sections")
    
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': True, 'msg': 'All tracks deleted successfully', 'tracks': []})
    
        flash('All tracks deleted. All related records cleared.')
        return redirect(url_for('manage_tracks'))
        
    except Exception as e:
        db.session.rollback()
        print(f"Error deleting all tracks: {e}")
        err_msg = 'Cannot delete all tracks because some are assigned to sections or subjects.' if 'FOREIGN KEY constraint failed' in str(e) or 'IntegrityError' in str(type(e).__name__) else 'Database error occurred during deletion.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': err_msg}), 500
        flash(err_msg, 'error')
        return redirect(url_for('manage_tracks'))

@app.route('/admin/sections/edit/<int:id>', methods=['POST'])
@login_required
def edit_section(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    try:
        section = Section.query.get_or_404(id)
        if not can_access_department(section.department):
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': 'Unauthorized.'}), 403
            flash('Unauthorized to edit this section.', 'error')
            return redirect(url_for('admin_sections'))

        old_name = section.name
        
        # Debug logging to identify missing fields in form submission
        print(f"DEBUG EDIT SECTION: id={id}, form_keys={list(request.form.keys())}")
        
        name = request.form.get('name', '').strip()
        new_grade = normalize_gl(request.form.get('grade_level'))
        
        # Clean naming: remove existing grade suffix if transitioning (e.g. Diamond_10 -> Diamond_9)
        import re
        name = re.sub(r'_\d+$', '', name) 
        if f"_{new_grade}" not in name:
            name = f"{name}_{new_grade}"
            
        # Duplicate prevention (excluding self) - Case-insensitive name safety
        existing = Section.query.filter(Section.name.ilike(name), Section.id != int(id)).first()
        if existing:
            error_msg = f'Error: Section name must be unique. "{name}" already exists.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 400
            flash(error_msg, 'error')
            return redirect(url_for('admin_sections'))

        new_track = request.form.get('track_select')
        
        section.name = name
        
        # Force preservation of non-nullable fields
        received_dept = request.form.get('department')
        if received_dept and received_dept.strip():
            received_dept = received_dept.strip().upper()
            if received_dept not in ['JHS', 'SHS']:
                received_dept = None
            if received_dept and not can_access_department(received_dept):
                error_msg = 'Unauthorized to move section to this department.'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': error_msg}), 403
                flash(error_msg, 'error')
                return redirect(url_for('admin_sections'))
            section.department = received_dept
        else:
            print(f"DEBUG: Department missing in form, keeping existing: {section.department}", flush=True)
        
        if new_grade:
            section.grade_level = new_grade
        else:
            print(f"DEBUG: Grade level missing in form, keeping existing: {section.grade_level}", flush=True)
            
        is_valid_domain, domain_err = validate_section_domain(section.grade_level, section.department)
        if not is_valid_domain:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': domain_err}), 400
            flash(domain_err, 'error')
            return redirect(url_for('admin_sections'))
            
        track_id = request.form.get('track_select')
        section.track_id = int(track_id) if (track_id and track_id != 'none' and track_id.isdigit()) else None
        
        adviser_id = request.form.get('adviser_id')
        room_id = request.form.get('room_id')
        
        # Robust ID parsing
        section.adviser_id = int(adviser_id) if (adviser_id and adviser_id.strip() and adviser_id.lower() != 'none') else None
        
        if section.adviser_id:
            existing_adv = Section.query.filter(Section.adviser_id == section.adviser_id, Section.id != section.id).first()
            if existing_adv:
                error_msg = f'Error: Teacher already assigned as adviser to Section "{existing_adv.name}".'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': error_msg}), 400
                flash(error_msg, 'error')
                return redirect(url_for('admin_sections'))
                
            teacher = Teacher.query.get(section.adviser_id)
            if teacher and teacher.department != 'Both' and teacher.department != section.department:
                error_msg = f'Error: Teacher {teacher.name} is a {teacher.department} teacher and cannot be assigned to a {section.department} section.'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': error_msg}), 400
                flash(error_msg, 'error')
                return redirect(url_for('admin_sections'))
                
            is_valid_cap, cap_msg = validate_adviser_capacity(teacher, section.department)
            if not is_valid_cap:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': cap_msg}), 400
                flash(cap_msg, 'error')
                return redirect(url_for('admin_sections'))
        
        parsed_room_id = int(room_id) if (room_id and room_id.strip() and room_id.lower() != 'none') else None
        
        # Shift validation for room assignment
        if parsed_room_id:
            settings_dict = {s.key: s.value for s in Setting.query.all()}
            inc_shift = get_section_shift(section.department, section.grade_level, settings_dict)
            is_valid, v_msg = validate_room_assignment(parsed_room_id, section.id, inc_shift, settings_dict)
            if not is_valid:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': v_msg}), 400
                flash(v_msg, 'error')
                return redirect(url_for('admin_sections'))
                
        section.room_id = parsed_room_id
        section.is_section_a = True if request.form.get('is_section_a') else False
    
        # Sync User account (Deprecated)
        # user = User.query.filter_by(username=old_name, role='student', related_id=section.id).first()
        # if user:
        #     user.username = section.name
            
        # Controlled update of Schedule only for Homeroom
        from models import ScheduleRun, Schedule
        active_run = ScheduleRun.query.filter_by(is_active=True).first()
        if active_run:
            homeroom_blocks = Schedule.query.filter(
                Schedule.run_id == active_run.id,
                Schedule.section_id == section.id,
                Schedule.subject.has(name='Homeroom')
            ).all()
            
            TBA_ID = 89
            for block in homeroom_blocks:
                if section.adviser_id:
                    block.teacher_id = section.adviser_id
                else:
                    block.teacher_id = TBA_ID
                    
        update_completeness(section)
        db.session.commit()
        
        # Ensure track exists in global settings if used
        if section.track:
            track_setting = Setting.query.filter_by(key='available_tracks').first()
            if not track_setting:
                track_setting = Setting(key='available_tracks', value='TVL,STEM,HUMSS')
                db.session.add(track_setting)
            current_tracks = [t.strip() for t in (track_setting.value or '').split(',') if t.strip()]
            if section.track and section.track not in current_tracks:
                current_tracks.append(section.track)
                track_setting.value = ','.join(sorted(current_tracks))
                db.session.commit()

        log_activity(current_user.username, current_user.role, f"Edited Section: {name}", "Sections")

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True, 
                'msg': 'Section updated!', 
                'row_html': render_template('partials/_section_row.html', s=section)
            })
            
        flash('Section updated.')
        return redirect(url_for('admin_sections'))
    except Exception as e:
        db.session.rollback()
        print(f"ERROR in edit_section: {str(e)}")
        err_msg = f"Error updating section: {str(e)}"
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': err_msg}), 500
        flash(err_msg, 'error')
        return redirect(url_for('admin_sections'))

@app.route('/admin/manage_tle')
@login_required
def manage_tle():
    if current_user.role not in ['admin', 'admin_jhs']: abort(403)
    
    batches = TLEBatch.query.all()
    sections = Section.query.all()
    tle_subjects = Subject.query.filter_by(is_tle_specialization=True).all()
    
    # Organize batches by grade level for UI
    batches_by_grade = {}
    for b in batches:
        if b.grade_level not in batches_by_grade:
            batches_by_grade[b.grade_level] = []
        batches_by_grade[b.grade_level].append(b)
        
    assigned_sections_map = {bs.section_id: bs.batch_id for bs in TLEBatchSection.query.all()}
    assigned_section_ids = list(assigned_sections_map.keys())
        
    return render_template('admin_manage_tle.html', 
                           batches_by_grade=batches_by_grade,
                           sections=sections,
                           tle_subjects=tle_subjects,
                           assigned_section_ids=assigned_section_ids,
                           assigned_sections_map=assigned_sections_map)

@app.route('/admin/tle/add_batch', methods=['POST'])
@login_required
def add_tle_batch():
    if current_user.role not in ['admin', 'admin_jhs']: 
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        abort(403)
    
    name = request.form.get('name', '').strip()
    grade_level = request.form.get('grade_level', '').strip()
    
    if current_user.role == 'admin_jhs' and str(grade_level) in ['11', '12']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized: Admin (JHS) cannot manage Grade 11-12 TLE batches.'}), 403
        abort(403)
        
    selected_section_ids = request.form.getlist('section_ids')
    
    if not name or not grade_level:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Batch name and grade level are required.'}), 400
        flash('Batch name and grade level are required.', 'error')
        return redirect(url_for('manage_tle'))
        
    # Validate duplicate assignment
    for sec_id in selected_section_ids:
        if sec_id.isdigit():
            existing = TLEBatchSection.query.filter_by(section_id=int(sec_id)).first()
            if existing:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': 'Section already assigned to an existing batch'}), 400
                abort(400)
    
    batch = TLEBatch(name=name, grade_level=normalize_gl(grade_level))
    db.session.add(batch)
    db.session.flush() # get batch ID
    
    for sec_id in selected_section_ids:
        if sec_id.isdigit():
            bs = TLEBatchSection(batch_id=batch.id, section_id=int(sec_id))
            db.session.add(bs)
            
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Created TLE Batch: {name}", "TLE Management")
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        from flask import render_template
        return jsonify({
            'success': True, 
            'msg': 'TLE Batch created successfully.',
            'row_html': render_template('partials/_tle_batch_card.html', b=batch),
            'grade': batch.grade_level
        })
        
    flash('TLE Batch created successfully.')
    return redirect(url_for('manage_tle'))

@app.route('/admin/tle/edit_batch/<int:id>', methods=['POST'])
@login_required
def edit_tle_batch(id):
    if current_user.role not in ['admin', 'admin_jhs']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        abort(403)
        
    batch = TLEBatch.query.get_or_404(id)
    if current_user.role == 'admin_jhs' and str(batch.grade_level) in ['11', '12']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized: Admin (JHS) cannot manage Grade 11-12 TLE batches.'}), 403
        abort(403)
        
    name = request.form.get('name', '').strip()
    if not name:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Batch name is required.'}), 400
        abort(400)
        
    selected_section_ids = request.form.getlist('section_ids')
    
    # Check for duplicates not in this batch
    for sec_id in selected_section_ids:
        if sec_id.isdigit():
            existing = TLEBatchSection.query.filter(TLEBatchSection.section_id == int(sec_id), TLEBatchSection.batch_id != id).first()
            if existing:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': 'One or more sections are already assigned to another batch'}), 400
                abort(400)
                
    batch.name = name
    
    existing_sections = TLEBatchSection.query.filter_by(batch_id=id).all()
    existing_sec_ids = [str(bs.section_id) for bs in existing_sections]
    
    for bs in existing_sections:
        if str(bs.section_id) not in selected_section_ids:
            db.session.delete(bs)
            
    for sec_id in selected_section_ids:
        if sec_id.isdigit() and sec_id not in existing_sec_ids:
            bs = TLEBatchSection(batch_id=id, section_id=int(sec_id))
            db.session.add(bs)
            
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Updated TLE Batch: {name}", "TLE Management")
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'msg': 'Batch updated successfully.'})
        
    flash('Batch updated successfully.')
    return redirect(url_for('manage_tle'))

@app.route('/admin/tle/delete_batch/<int:id>', methods=['POST'])
@login_required
def delete_tle_batch(id):
    if current_user.role not in ['admin', 'admin_jhs']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        abort(403)
    
    batch = TLEBatch.query.get_or_404(id)
    
    if current_user.role == 'admin_jhs' and str(batch.grade_level) in ['11', '12']:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized: Admin (JHS) cannot manage Grade 11-12 TLE batches.'}), 403
        abort(403)
        
    name = batch.name
    db.session.delete(batch)
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Deleted TLE Batch: {name}", "TLE Management")
    flash('TLE Batch deleted successfully.')
    return redirect(url_for('manage_tle'))

@app.route('/admin/tle/delete_grade/<grade>', methods=['POST'])
@login_required
def delete_grade_tle(grade):
    if current_user.role not in ['admin', 'admin_jhs']: return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    
    if current_user.role == 'admin_jhs' and str(grade) in ['11', '12']:
        return jsonify({'success': False, 'error': 'Unauthorized: Admin (JHS) cannot delete Grade 11-12 TLE batches.'}), 403
        
    try:
        batches = TLEBatch.query.filter_by(grade_level=grade).all()
        batch_ids = [b.id for b in batches]
        batch_count = len(batches)
        
        if batch_ids:
            TLEBatchSection.query.filter(TLEBatchSection.batch_id.in_(batch_ids)).delete(synchronize_session=False)
            TLEBatch.query.filter_by(grade_level=grade).delete(synchronize_session=False)
            db.session.commit()
            
        log_activity(current_user.username, current_user.role, f"{current_user.role.capitalize()} deleted all {batch_count} Grade {grade} TLE Batch records.", "TLE Management")
        return jsonify({'success': True, 'msg': f'Successfully deleted {batch_count} Grade {grade} TLE batches.'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/admin/subjects', methods=['GET', 'POST'])
@login_required
def admin_subjects():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        department = request.form.get('department')
        
        if not can_access_department(department):
            error_msg = 'Unauthorized to add subjects for this department.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 403
            flash(error_msg, 'error')
            return redirect(url_for('admin_subjects'))
            
        
        # Duplicate subject prevention (Case-insensitive)
        existing = Subject.query.filter(Subject.name.ilike(name), Subject.department == department).first()
        if existing:
            error_msg = f'Error: Subject "{name}" already exists in {department}.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 400
            flash(error_msg, 'error')
            return redirect(url_for('admin_subjects'))

        try:
            # Safe parsing with defaults
            duration_raw = request.form.get('duration_mins', '0')
            duration = int(duration_raw) if (duration_raw and duration_raw.isdigit()) else 0
            
            requires_lab = True if request.form.get('requires_lab') else False
            
            if requires_lab:
                lec_raw = request.form.get('lecture_sessions', '0')
                lab_raw = request.form.get('lab_sessions', '0')
                lecture_sessions = int(lec_raw) if (lec_raw and lec_raw.isdigit()) else 0
                lab_sessions = int(lab_raw) if (lab_raw and lab_raw.isdigit()) else 0
                meetings = lecture_sessions + lab_sessions
            else:
                meetings_raw = request.form.get('meetings_per_week')
                meetings = int(meetings_raw) if (meetings_raw and meetings_raw.isdigit()) else None
                lecture_sessions = meetings if meetings is not None else 0
                lab_sessions = 0
            
            track_ids = request.form.getlist('track_select')
            track_ids = [int(t) for t in track_ids if t.strip() and t.isdigit()]
            
            category = request.form.get('category')
            lab_room_id_raw = request.form.get('lab_room_id')
            lab_room_id = int(lab_room_id_raw) if requires_lab and lab_room_id_raw and lab_room_id_raw.isdigit() else None
            is_tle_specialization = True if request.form.get('is_tle_specialization') else False
            
            
            subject = Subject(
                name=name, 
                department=department,
                category=category,
                requires_lab=requires_lab,
                is_tle_specialization=is_tle_specialization,
                duration_mins=duration,
                meetings_per_week=meetings,
                lecture_sessions=lecture_sessions,
                lab_sessions=lab_sessions,
                lab_room_id=lab_room_id,
                grade_level=','.join([normalize_gl(g) for g in request.form.getlist('grade_level')])
            )
            
            if track_ids:
                subject.tracks = Track.query.filter(Track.id.in_(track_ids)).all()
                
            db.session.add(subject)
            db.session.flush() # flush to generate ID if needed by is_complete
            update_completeness(subject)
            db.session.commit()
            
            # Custom track insertion removed, only predefined tracks are allowed.
            
            log_activity(current_user.username, current_user.role, f"Created Subject: {name}", "Subjects")

            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({
                    'success': True, 
                    'msg': 'Subject added!', 
                    'row_html': render_template('partials/_subject_row.html', s=subject), 
                    'dept': department
                })

            flash('Subject added.')
            return redirect(url_for('admin_subjects'))
        except Exception as e:
            db.session.rollback()
            print(f"ERROR in admin_subjects POST: {str(e)}") # Console debug
            error_msg = f'Error adding subject: {str(e)}'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 500
            flash(error_msg, 'error')
            return redirect(url_for('admin_subjects'))
        
    # Sort subjects strictly alphabetically (A-Z)
    subjects = filter_queryset_by_department(Subject.query, Subject).filter_by(is_system=False).all()
    subjects.sort(key=lambda x: natural_sort_key(x.name))
    tracks = Track.query.order_by(Track.name).all()
    laboratories = filter_queryset_by_department(Classroom.query, Classroom).filter_by(room_type='Laboratory').order_by(Classroom.name).all()
    return render_template('admin_subjects.html', subjects=subjects, tracks=tracks, laboratories=laboratories)

@app.route('/admin/subjects/delete/<int:id>')
@login_required
def delete_subject(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    s = Subject.query.get_or_404(id)
    if not can_access_department(s.department):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Unauthorized.'}), 403
        flash('Unauthorized to delete this subject.', 'error')
        return redirect(url_for('admin_subjects'))

    # Check if assigned to Teachers
    all_teachers = [t for t in Teacher.query.all() if t.name.lower() != 'tba']
    assigned_teachers = [t.name for t in all_teachers if s.name in [sub_name.strip() for sub_name in str(t.subjects or '').split(',')]]
    if assigned_teachers:
        error_msg = f"Cannot delete: Subject '{s.name}' is assigned to Teachers: {', '.join(assigned_teachers[:2])}..."
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': error_msg}), 400
        flash(error_msg, 'error')
        return redirect(url_for('admin_subjects'))

    # Cascade remove schedules and tracks
    Schedule.query.filter_by(subject_id=id).delete()
    TeacherAssignmentTarget.query.filter_by(subject_id=id).delete()
    s.tracks = []
    db.session.delete(s)
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Deleted Subject ID: {id}", "Subjects")
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'msg': 'Subject deleted.'})
    flash('Subject deleted.')
    return redirect(url_for('admin_subjects'))

@app.route('/admin/subjects/edit/<int:id>', methods=['POST'])
@login_required
def edit_subject(id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    try:
        subject = Subject.query.get_or_404(id)
        if not can_access_department(subject.department):
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': 'Unauthorized.'}), 403
            flash('Unauthorized to edit this subject.', 'error')
            return redirect(url_for('admin_subjects'))

        name = request.form.get('name', '').strip()
        department = request.form.get('department')
        
        # Duplicate subject prevention (Case-insensitive, excluding self)
        existing = Subject.query.filter(Subject.name.ilike(name), Subject.department == department, Subject.id != int(id)).first()
        if existing:
            error_msg = f'Error: Subject "{name}" already exists in {department}.'
            print(f"COLLISION: Subject '{name}' (ID: {id}) collided with existing ID {existing.id}")
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 400
            flash(error_msg, 'error')
            return redirect(url_for('admin_subjects'))
            
        # OCC Version Check
        submitted_version = request.form.get('data_version', type=int)
        if submitted_version and subject.data_version and submitted_version < subject.data_version:
            error_msg = f'Conflict: Subject "{subject.name}" was modified by another user. Please refresh and try again.'
            db.session.rollback()
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error_msg}), 409
            flash(error_msg, 'error')
            return redirect(url_for('admin_subjects'))
            
        # Increment Version
        subject.data_version = (subject.data_version or 1) + 1
            
        # Debug logging
        print(f"DEBUG EDIT SUBJECT: id={id}, requires_lab_raw={request.form.get('requires_lab')}, form_keys={list(request.form.keys())}", flush=True)
        
        # Safe parsing with defaults
        duration_raw = request.form.get('duration_mins')
        subject.duration_mins = int(duration_raw) if (duration_raw and duration_raw.isdigit()) else subject.duration_mins
        
        val = request.form.get('requires_lab')
        subject.requires_lab = bool(val and str(val).lower() in ['1', 'true', 'yes', 'on'])
        
        with open('debug_requires_lab.txt', 'a') as f:
            f.write(f"EDIT_SUBJECT id={id}\n")
            f.write(f"  Raw val: {repr(val)}\n")
            f.write(f"  Evaluated bool: {subject.requires_lab}\n")
            f.write(f"  Form keys: {list(request.form.keys())}\n")
            
        print(f"DEBUG EDIT SUBJECT: raw={val}, evaluated={subject.requires_lab}", flush=True)
        
        tle_val = request.form.get('is_tle_specialization')
        subject.is_tle_specialization = bool(tle_val and str(tle_val).lower() in ['1', 'true', 'yes', 'on'])

        subject.name = name
        
        # Force preservation
        received_dept = request.form.get('department')
        if received_dept and received_dept.strip():
            subject.department = received_dept
        else:
            print(f"DEBUG: Subject department missing, keeping existing: {subject.department}", flush=True)
        
        # Process session allocations
        meetings_raw = request.form.get('meetings_per_week')
        if subject.requires_lab:
            lec_raw = request.form.get('lecture_sessions')
            lab_raw = request.form.get('lab_sessions')
            
            def safe_int(val, fallback):
                try:
                    return int(val)
                except (TypeError, ValueError):
                    return fallback
            
            lec = safe_int(lec_raw, subject.lecture_sessions)
            lab = safe_int(lab_raw, subject.lab_sessions)
            
            subject.lecture_sessions = lec
            subject.lab_sessions = lab
            
            # STRICT Invariant: sum of sessions = meetings per week
            if lec > 0 or lab > 0:
                subject.meetings_per_week = lec + lab
            else:
                if meetings_raw is None or meetings_raw.strip() == '':
                    subject.meetings_per_week = None
                elif meetings_raw.isdigit():
                    subject.meetings_per_week = int(meetings_raw)
        else:
            if meetings_raw is None or meetings_raw.strip() == '':
                subject.meetings_per_week = None
            elif meetings_raw.isdigit():
                subject.meetings_per_week = int(meetings_raw)
                
            subject.lecture_sessions = subject.meetings_per_week if subject.meetings_per_week is not None else 0
            subject.lab_sessions = 0
        
        received_gl_list = request.form.getlist('grade_level')
        if received_gl_list:
            subject.grade_level = ','.join([normalize_gl(g) for g in received_gl_list])
        else:
            print(f"DEBUG: Subject grade level missing, keeping existing: {subject.grade_level}", flush=True)
        
        track_ids = request.form.getlist('track_select')
        track_ids = [int(t) for t in track_ids if t.strip() and t.isdigit()]
        if track_ids:
            subject.tracks = Track.query.filter(Track.id.in_(track_ids)).all()
        else:
            subject.tracks = []
        subject.category = request.form.get('category')
        
        if subject.requires_lab:
            lab_room_id_raw = request.form.get('lab_room_id')
            subject.lab_room_id = int(lab_room_id_raw) if lab_room_id_raw and lab_room_id_raw.isdigit() else None
        else:
            subject.lab_room_id = None
            
        update_completeness(subject)
        
        db.session.commit()
        
        log_activity(current_user.username, current_user.role, f"Edited Subject: {name}", "Subjects")
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True, 
                'msg': 'Subject updated!', 
                'row_html': render_template('partials/_subject_row.html', s=subject)
            })
            
        flash('Subject updated.')
        return redirect(url_for('admin_subjects'))
    except Exception as e:
        db.session.rollback()
        print(f"ERROR in edit_subject: {str(e)}") # Console debug
        error_msg = f'Error updating subject: {str(e)}'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': error_msg}), 500
        flash(error_msg, 'error')
        return redirect(url_for('admin_subjects'))

def parse_bulk_bool(value):
    if value == 'true': return True
    if value == 'false': return False
    return None

@app.route('/admin/bulk_edit/<module>', methods=['POST'])
@login_required
def admin_bulk_edit(module):
    print("REQUEST FORM:", dict(request.form))
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    selected_ids = request.form.getlist('selected_ids')
    if not selected_ids:
        flash("No items selected.")
        return redirect(url_for(f'admin_{module}'))
    
    confirm_overwrite = request.form.get('confirm_overwrite') == 'true'
    
    try:
        if module == 'teachers':
            teachers = Teacher.query.filter(Teacher.id.in_(selected_ids)).all()
            max_hours = request.form.get('max_hours_per_day')
            stay_window = request.form.get('stay_window_hours')
            pref_days = request.form.get('preferred_days')
            subjects = request.form.getlist('subjects')
            grade_levels = request.form.getlist('grade_levels')
            is_master = parse_bulk_bool(request.form.get('is_master'))
            prioritize_section_a_input = parse_bulk_bool(request.form.get('prioritize_section_a'))
            department = request.form.get('department')
            
            for t in teachers:
                if max_hours: t.max_hours_per_day = int(max_hours)
                if stay_window: t.stay_window_hours = int(stay_window)
                if pref_days: t.preferred_days = pref_days
                if subjects: t.subjects = ','.join(subjects)
                if grade_levels: t.grade_levels = ','.join([normalize_gl(g) for g in grade_levels])
                if is_master is not None: t.is_master = is_master
                
                # Enforce prioritize_section_a can only be True if they are a Master Teacher
                if prioritize_section_a_input is not None:
                    t.prioritize_section_a = prioritize_section_a_input and t.is_master
                elif not t.is_master:
                    t.prioritize_section_a = False
                    
                if department: t.department = department
                
                update_completeness(t)
                
        elif module == 'classrooms':
            rooms = Classroom.query.filter(Classroom.id.in_(selected_ids)).all()
            room_type = request.form.get('room_type')
            building = request.form.get('building')
            for r in rooms:
                if room_type: r.room_type = room_type
                if building: r.building = building
                update_completeness(r)
                
        elif module == 'sections':
            sections = Section.query.filter(Section.id.in_(selected_ids)).all()
            adviser_id = request.form.get('adviser_id')
            room_id = request.form.get('room_id')
            track = request.form.get('track_select')
            is_sec_a = parse_bulk_bool(request.form.get('is_section_a'))
            department = request.form.get('department')
            grade_level = request.form.get('grade_level')
            
            success_count = 0
            failed_count = 0
            errors = []
            
            settings_dict = {setting.key: setting.value for setting in Setting.query.all()}
            teachers_dict = {t.id: t for t in Teacher.query.all()}
            
            for s in sections:
                section_errors = []
                
                # 1. Enforce strict RBAC on the section's current department
                if not can_access_department(s.department):
                    errors.append(f"{s.name}: unauthorized access")
                    failed_count += 1
                    continue
            
                # Prepare and validate target department if provided
                new_dept = department.strip().upper() if department else None
                if new_dept and new_dept not in ['JHS', 'SHS']:
                    new_dept = None
                if new_dept and not can_access_department(new_dept):
                    errors.append(f"{s.name}: unauthorized target department ({new_dept})")
                    failed_count += 1
                    continue
                
                target_dept = new_dept or s.department
                target_grade = normalize_gl(grade_level) if grade_level else s.grade_level
            
                is_valid_domain, domain_err = validate_section_domain(target_grade, target_dept)
                if not is_valid_domain:
                    errors.append(f"{s.name}: {domain_err}")
                    failed_count += 1
                    continue
                
                parsed_adviser_id = None
                if adviser_id:
                    parsed_adviser_id = int(adviser_id) if adviser_id != 'none' else None
                    if parsed_adviser_id:
                        existing_adv = Section.query.filter(Section.adviser_id == parsed_adviser_id, Section.id != s.id).first()
                        if existing_adv:
                            section_errors.append(f"Teacher already assigned to {existing_adv.name}")
                        else:
                            teacher = teachers_dict.get(parsed_adviser_id)
                            target_dept = new_dept or s.department
                            if teacher and teacher.department != 'Both' and teacher.department != target_dept:
                                section_errors.append(f"Teacher {teacher.name} cannot be assigned to {target_dept}")
                            else:
                                is_valid_cap, cap_msg = validate_adviser_capacity(teacher, target_dept)
                                if not is_valid_cap:
                                    section_errors.append(cap_msg)

                parsed_room_id = None
                if room_id:
                    parsed_room_id = int(room_id) if room_id != 'none' else None
                    if parsed_room_id:
                        inc_shift = get_section_shift(target_dept, target_grade, settings_dict)
                        is_valid, v_msg = validate_room_assignment(parsed_room_id, s.id, inc_shift, settings_dict)
                        if not is_valid:
                            section_errors.append(v_msg)
            
                if section_errors:
                    errors.append(f"{s.name}: " + " | ".join(section_errors))
                    failed_count += 1
                    continue
                
                # Validation passed, apply changes
                if adviser_id:
                    s.adviser_id = parsed_adviser_id
                if room_id:
                    s.room_id = parsed_room_id
                if track:
                    s.track_id = None if track == 'none' else int(track)
                if is_sec_a is not None:
                    s.is_section_a = is_sec_a
                if new_dept:
                    s.department = new_dept
                if grade_level:
                    s.grade_level = normalize_gl(grade_level)
                
                update_completeness(s)
                success_count += 1
            
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                db.session.commit()
                return jsonify({
                    'success': True,
                    'success_count': success_count,
                    'failed_count': failed_count,
                    'errors': errors
                })
        
            db.session.commit()
            if errors:
                flash(f"Updated {success_count} sections. {failed_count} failed.", 'warning')
            else:
                flash(f"Successfully updated {success_count} sections.", 'success')
            return redirect(url_for('admin_sections'))
            
        elif module == 'subjects':
            subs = Subject.query.filter(Subject.id.in_(selected_ids)).all()
            
            dirty_fields = []
            dirty_raw = request.form.get('dirty_fields')
            if dirty_raw:
                try:
                    dirty_fields = json.loads(dirty_raw)
                except:
                    pass
            
            # PRE-VALIDATE ALL SUBJECTS FOR OCC
            for s in subs:
                submitted_version = request.form.get(f'versions_{s.id}', type=int)
                if submitted_version and s.data_version and submitted_version < s.data_version:
                    error_msg = f'Conflict: Subject "{s.name}" was modified recently. Bulk update aborted.'
                    db.session.rollback()
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return jsonify({'success': False, 'msg': error_msg}), 409
                    flash(error_msg, 'error')
                    return redirect(url_for('admin_subjects'))
                
            for s in subs:
                # Increment Version
                s.data_version = (s.data_version or 1) + 1
            
                if 'department' in dirty_fields:
                    department = request.form.get('department')
                    if department and department.strip():
                        s.department = department
            
                if 'name' in dirty_fields:
                    name = request.form.get('name', '').strip()
                    if name:
                        existing = Subject.query.filter(Subject.name.ilike(name), Subject.department == s.department, Subject.id != s.id).first()
                        if existing:
                            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                                return jsonify({'success': False, 'msg': f'Error: Subject "{name}" already exists in {s.department}.'}), 400
                            flash(f'Error: Subject "{name}" already exists in {s.department}.', 'error')
                            return redirect(url_for('admin_subjects'))
                        s.name = name
                
                if 'duration_mins' in dirty_fields:
                    duration_raw = request.form.get('duration_mins')
                    if duration_raw and duration_raw.isdigit():
                        s.duration_mins = int(duration_raw)
                
                if 'requires_lab' in dirty_fields:
                    req_lab = request.form.get('requires_lab')
                    s.requires_lab = bool(req_lab in ['1', 'true', 'yes', 'on'])
                
                if 'is_tle_specialization' in dirty_fields:
                    tle_val = request.form.get('is_tle_specialization')
                    s.is_tle_specialization = bool(tle_val in ['1', 'true', 'yes', 'on'])
            
                # Use 'meetings_per_week' and 'lecture_sessions' logic only if related fields were dirtied
                if 'meetings_per_week' in dirty_fields or 'lecture_sessions' in dirty_fields or 'lab_sessions' in dirty_fields or 'requires_lab' in dirty_fields:
                    meetings_raw = request.form.get('meetings_per_week')
                
                    if s.requires_lab:
                        lec_raw = request.form.get('lecture_sessions')
                        lab_raw = request.form.get('lab_sessions')
                    
                        def safe_int(val, fallback):
                            try:
                                return int(val)
                            except (TypeError, ValueError):
                                return fallback
                    
                        lec = safe_int(lec_raw, s.lecture_sessions) if 'lecture_sessions' in dirty_fields else s.lecture_sessions
                        lab = safe_int(lab_raw, s.lab_sessions) if 'lab_sessions' in dirty_fields else s.lab_sessions
                    
                        s.lecture_sessions = lec
                        s.lab_sessions = lab
                    
                        if lec > 0 or lab > 0:
                            s.meetings_per_week = lec + lab
                        else:
                            if 'meetings_per_week' in dirty_fields and meetings_raw and meetings_raw.isdigit():
                                s.meetings_per_week = int(meetings_raw)
                            
                    else:
                        if 'meetings_per_week' in dirty_fields and meetings_raw and meetings_raw.isdigit():
                            s.meetings_per_week = int(meetings_raw)
                        s.lecture_sessions = s.meetings_per_week if s.meetings_per_week is not None else 0
                        s.lab_sessions = 0
                        s.lab_room_id = None
                    
                if 'lab_room_id' in dirty_fields and s.requires_lab:
                    lab_room_id_raw = request.form.get('lab_room_id')
                    if lab_room_id_raw:
                        if lab_room_id_raw == 'none':
                            s.lab_room_id = None
                        elif lab_room_id_raw.isdigit():
                            s.lab_room_id = int(lab_room_id_raw)
                
                if 'grade_level' in dirty_fields:
                    received_gl_list = request.form.getlist('grade_level')
                    if received_gl_list:
                        s.grade_level = ','.join([normalize_gl(g) for g in received_gl_list])
                
                if 'track_select' in dirty_fields:
                    track_ids = request.form.getlist('track_select')
                    track_ids = [int(t) for t in track_ids if t.strip() and t.isdigit()]
                    if track_ids:
                        s.tracks = Track.query.filter(Track.id.in_(track_ids)).all()
                    else:
                        s.tracks = []
                
                if 'category' in dirty_fields:
                    cat = request.form.get('category')
                    if cat:
                        s.category = cat
            
                update_completeness(s)
            
            db.session.commit()
        
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                updates = []
                for s in subs:
                    row_html = render_template('partials/_subject_row.html', s=s, is_complete=lambda x: x.data_status == 'Complete')
                    updates.append({'id': s.id, 'row_html': row_html})
                return jsonify({'success': True, 'msg': f"Updated {len(selected_ids)} subjects.", 'updates': updates})
            
    except Exception as e:
        db.session.rollback()
        error_msg = f'An error occurred: {str(e)}'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'msg': error_msg}), 500
        flash(error_msg, 'error')
        return redirect(url_for(f'admin_{module}'))
        
    flash(f"Updated {len(selected_ids)} records in {module}.")
    return redirect(url_for(f'admin_{module}'))

@app.route('/admin/<module>/import', methods=['POST'])
@login_required
def admin_bulk_import(module):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    import csv
    import io
    
    file = request.files.get('file')
    if not file or not file.filename.endswith('.csv'):
        flash('Invalid file. Please upload a CSV file.', 'error')
        return redirect(request.referrer)
        
    stream = io.StringIO(file.stream.read().decode("UTF8"), newline=None)
    csv_reader = csv.DictReader(stream)
    
    added_count = 0
    imported_objects = []
    try:
        for row in csv_reader:
            # Clean keys
            row = {k.strip().lower(): v.strip() for k, v in row.items() if k}
            
            if module == 'teachers':
                name = row.get('name')
                if not name: continue
                teacher = Teacher.query.filter_by(name=name).first() or Teacher(name=name)
                teacher.department = row.get('department', 'JHS')
                teacher.grade_levels = row.get('grade_levels', '')
                teacher.subjects = row.get('subjects', '')
                teacher.max_hours_per_day = int(row.get('max_hours_per_day', 6))
                teacher.stay_window_hours = int(row.get('stay_window_hours', 0))
                teacher.is_master = row.get('is_master', '').lower() in ['yes', 'true', '1']
                if not teacher.id: db.session.add(teacher)
                db.session.flush()
                
                TeacherAssignmentTarget.query.filter_by(teacher_id=teacher.id).delete()
                targets_str = row.get('assignment targets', '')
                if targets_str:
                    for t_item in targets_str.split(','):
                        t_item = t_item.strip()
                        if not t_item: continue
                        parts = t_item.split(':')
                        if len(parts) == 2:
                            subj_name = parts[0].strip()
                            t_secs = parts[1].strip()
                            if t_secs.isdigit():
                                subj = Subject.query.filter(Subject.name.ilike(subj_name)).first()
                                if subj:
                                    db.session.add(TeacherAssignmentTarget(
                                        teacher_id=teacher.id,
                                        subject_id=subj.id,
                                        target_sections=int(t_secs)
                                    ))
                                    
                imported_objects.append(teacher)
                
            elif module == 'classrooms':
                name = row.get('name')
                if not name: continue
                room = Classroom.query.filter_by(name=name).first() or Classroom(name=name)
                room.room_type = row.get('room_type', 'Room')
                room.building = row.get('building', 'JHS')
                if not room.id: db.session.add(room)
                imported_objects.append(room)
                
            elif module == 'sections':
                name = row.get('name')
                if not name: continue
                section = Section.query.filter_by(name=name).first() or Section(name=name)
                section.department = row.get('department', 'JHS')
                section.grade_level = row.get('grade_level', '7')
                track_name = row.get('track', '').strip()
                if track_name:
                    track_obj = Track.query.filter(Track.name.ilike(track_name)).first()
                    section.track_id = track_obj.id if track_obj else None
                else:
                    section.track_id = None
                
                adv_name = row.get('adviser_name')
                if adv_name:
                    adv = Teacher.query.filter(Teacher.name.ilike(adv_name)).first()
                    if adv: section.adviser_id = adv.id
                
                room_name = row.get('room_name')
                if room_name:
                    rm = Classroom.query.filter(Classroom.name.ilike(room_name)).first()
                    if rm: section.room_id = rm.id
                if not section.id: db.session.add(section)
                imported_objects.append(section)
                
            elif module == 'subjects':
                name = row.get('name')
                if not name: continue
                dept = row.get('department', 'JHS')
                subject = Subject.query.filter_by(name=name, department=dept).first() or Subject(name=name, department=dept)
                subject.duration_mins = int(row.get('duration_mins', 60))
                subject.meetings_per_week = int(row.get('meetings_per_week', 1))
                subject.grade_level = row.get('grade_level', '7')
                track_str = row.get('track', '').strip()
                if track_str:
                    track_names = [t.strip() for t in track_str.split(',') if t.strip()]
                    tracks_objs = Track.query.filter(Track.name.in_(track_names)).all()
                    subject.tracks = tracks_objs
                else:
                    subject.tracks = []
                subject.requires_lab = row.get('requires_lab', '').lower() in ['yes', 'true', '1']
                if not subject.id: db.session.add(subject)
                imported_objects.append(subject)
                
            added_count += 1
            
        db.session.flush()
        for obj in imported_objects:
            update_completeness(obj)
            
        db.session.commit()
        flash(f'Successfully imported {added_count} records to {module}.')
    except Exception as e:
        db.session.rollback()
        flash(f'Import error: {str(e)}', 'error')
        
    return redirect(request.referrer)

@app.route('/admin/settings', methods=['GET', 'POST'])
@login_required
def admin_settings():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: abort(403)
    if request.method == 'POST':
        try:
            user_dept = current_user_department()
            
            # Handle checkboxes and other inputs
            # First clear all previous shift grade levels
            if user_dept in ['ALL', 'JHS']:
                Setting.query.filter(Setting.key.like('jhs_am_grade_%')).delete()
                Setting.query.filter(Setting.key.like('jhs_pm_grade_%')).delete()
            if user_dept in ['ALL', 'SHS']:
                Setting.query.filter(Setting.key.like('shs_am_grade_%')).delete()
                Setting.query.filter(Setting.key.like('shs_pm_grade_%')).delete()
            
            # Handle multi-select checkboxes explicitly
            allowed_list_keys = []
            if user_dept == 'ALL': allowed_list_keys = ['active_days', 'jhs_special_days', 'shs_special_days']
            elif user_dept == 'JHS': allowed_list_keys = ['jhs_special_days']
            elif user_dept == 'SHS': allowed_list_keys = ['shs_special_days']
            
            for lst_key in allowed_list_keys:
                lst_val = request.form.getlist(lst_key)
                if lst_val:
                    lst_str = ','.join(lst_val)
                    setting = Setting.query.filter_by(key=lst_key).first()
                    if not setting:
                        setting = Setting(key=lst_key, value=lst_str)
                        db.session.add(setting)
                    else:
                        setting.value = lst_str

            # If unchecked, they won't be in request.form, so clear them if they were completely unchecked
            clear_keys = []
            if user_dept == 'ALL': clear_keys = ['active_days', 'jhs_special_days', 'shs_special_days', 'jhs_special_enabled', 'shs_special_enabled', 'jhs_standard_weekly_load', 'shs_standard_weekly_load']
            elif user_dept == 'JHS': clear_keys = ['jhs_special_days', 'jhs_special_enabled']
            elif user_dept == 'SHS': clear_keys = ['shs_special_days', 'shs_special_enabled']
            
            for lst_key in clear_keys:
                if not request.form.get(lst_key) and not request.form.getlist(lst_key):
                    setting = Setting.query.filter_by(key=lst_key).first()
                    if setting:
                        setting.value = ''

            for key, value in request.form.items():
                if key in ['active_days', 'jhs_special_days', 'shs_special_days']: continue # Handled above
                
                # Department Isolation Check for normal fields
                if user_dept == 'JHS' and not (key.startswith('jhs_') or (key.startswith('grade_') and int(key.split('_')[1]) <= 10)): continue
                if user_dept == 'SHS' and not (key.startswith('shs_') or (key.startswith('grade_') and int(key.split('_')[1]) > 10)): continue
                if user_dept != 'ALL' and not (key.startswith('jhs_') or key.startswith('shs_') or key.startswith('grade_')): continue
                
                setting = Setting.query.filter_by(key=key).first()
                if not setting:
                    setting = Setting(key=key, value=value)
                    db.session.add(setting)
                else:
                    setting.value = value
            db.session.commit()
            
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.headers.get('Accept') == 'application/json':
                return jsonify({'success': True, 'message': 'Settings updated successfully.'})
                
            flash('Settings updated.')
            return redirect(url_for('admin_settings'))
            
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error saving admin settings: {str(e)}")
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.headers.get('Accept') == 'application/json':
                return jsonify({'success': False, 'error': 'Internal server error while saving settings.'}), 500
            flash('Failed to save settings due to a server error.', 'error')
            return redirect(url_for('admin_settings'))
    
    settings = {s.key: s.value for s in Setting.query.all()}
    teachers = [t for t in Teacher.query.all() if t.name.lower() != 'tba']
    teachers.sort(key=lambda x: natural_sort_key(x.name))
    return render_template('admin_settings.html', settings=settings, teachers=teachers)

@app.route('/admin/change_password', methods=['GET', 'POST'])
@login_required
def admin_change_password():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: abort(403)
    if request.method == 'POST':
        user_username = request.form.get('user_username')
        new_password = request.form.get('new_password')
        reset_type = request.form.get('reset_type')
        user = User.query.filter_by(username=user_username).first()
        if user:
            # Department isolation check
            user_dept = current_user_department()
            if user_dept != 'ALL':
                allowed = False
                if user.role == f'admin_{user_dept.lower()}':
                    allowed = True
                elif user.role == 'teacher' and user.related_id:
                    teacher = Teacher.query.get(user.related_id)
                    if teacher and (teacher.department == user_dept or teacher.department == 'Both' or not teacher.department):
                        allowed = True
                if not allowed:
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return jsonify({'success': False, 'error': 'Unauthorized to modify this user.'})
                    flash("Unauthorized to modify this user.", "error")
                    return redirect(url_for('admin_change_password'))

            if user.is_super_admin and current_user.id != user.id:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'success': False, 'error': 'Unauthorized. Cannot modify other Super Admin credentials.'})
                flash("Unauthorized. Cannot modify other Super Admin credentials.", "error")
                return redirect(url_for('admin_change_password'))

            if reset_type == 'default':
                new_password = get_default_password()
                log_msg = f"Reset password for {user.username} to default"
            else:
                log_msg = f"Changed password for {user.username} manually"
                
            user.password = generate_password_hash(new_password)
            user.password_updated_at = datetime.now()
            db.session.commit()
            log_activity(current_user.username, current_user.role, log_msg, 'Users')
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                formatted_time = user.password_updated_at.strftime('%Y-%m-%d %I:%M %p')
                return jsonify({
                    'success': True,
                    'msg': f"Password updated successfully for {user.username}",
                    'username': user.username,
                    'updated_at': formatted_time
                })
            flash(f"Password changed for user {user.username}")
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': f"User '{user_username}' not found."})
            flash(f"User '{user_username}' not found.")
        return redirect(url_for('admin_change_password'))
    
    user_dept = current_user_department()
    if user_dept == 'ALL':
        users = User.query.all()
    else:
        users = []
        for u in User.query.all():
            if u.role == f'admin_{user_dept.lower()}':
                users.append(u)
            elif u.role == 'teacher' and u.related_id:
                teacher = Teacher.query.get(u.related_id)
                if teacher and (teacher.department == user_dept or teacher.department == 'Both' or not teacher.department):
                    users.append(u)
                    
    users.sort(key=lambda x: natural_sort_key(x.username))
    sections = filter_queryset_by_department(Section.query, Section).all()
    sections.sort(key=lambda x: natural_sort_key(x.name))
    return render_template('admin_password.html', users=users, sections=sections, default_password=get_default_password())

@app.route('/admin/setup/activate/<int:run_id>', methods=['POST'])
@login_required
def activate_run(run_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    run = ScheduleRun.query.get_or_404(run_id)
    
    if run.department:
        ScheduleRun.query.filter_by(department=run.department, is_active=True).update({ScheduleRun.is_active: False})
    else:
        ScheduleRun.query.update({ScheduleRun.is_active: False})
        
    run.is_active = True
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Activated schedule run ID: {run_id}", "AI Engine")
    return jsonify({'success': True})

@app.route('/admin/settings/toggle_schedules_published', methods=['POST'])
@login_required
def toggle_schedules_published():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    data = request.get_json() or {}
    publish_status = 'true' if data.get('published') else 'false'
    setting = Setting.query.filter_by(key='schedules_published').first()
    if not setting:
        setting = Setting(key='schedules_published', value=publish_status)
        db.session.add(setting)
    else:
        setting.value = publish_status
    db.session.commit()
    log_activity(current_user.username, current_user.role, f"Set Schedules Visibility to {'ON' if publish_status=='true' else 'OFF'}", "AI Engine")
    return jsonify({'success': True, 'published': publish_status == 'true'})

@app.route('/admin/default_password', methods=['POST'])
@login_required
def admin_default_password():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    
    action = request.form.get('action')
    if action == 'update_default':
        new_default = request.form.get('new_default')
        if not new_default: return jsonify({'success': False, 'error': 'Password cannot be empty'})
        setting = Setting.query.filter_by(key='default_password').first()
        if not setting:
            setting = Setting(key='default_password', value=new_default)
            db.session.add(setting)
        else:
            setting.value = new_default
        db.session.commit()
        log_activity(current_user.username, current_user.role, "Updated Default Password Setting", "Settings")
        return jsonify({'success': True, 'msg': 'Default password updated successfully.'})
        
    elif action == 'bulk_apply':
        apply_target = request.form.get('apply_target')
        default_pw = get_default_password()
        
        query = User.query
        if apply_target == 'teachers':
            query = query.filter_by(role='teacher')
            target_name = "Teachers"
        elif apply_target == 'students':
            query = query.filter_by(role='student')
            target_name = "Students"
        elif apply_target == 'admins':
            query = query.filter_by(role='admin')
            target_name = "Admins"
        else:
            return jsonify({'success': False, 'error': 'Invalid target'})
            
        users = query.all()
        count = 0
        for u in users:
            if getattr(u, 'is_super_admin', False): continue
            u.password = generate_password_hash(default_pw)
            u.password_updated_at = datetime.now()
            count += 1
            
        db.session.commit()
        log_activity(current_user.username, current_user.role, f"Bulk Reset Passwords to Default ({target_name})", "Users")
        return jsonify({'success': True, 'msg': f'Successfully applied default password to {count} {target_name}.'})
        
    return jsonify({'success': False, 'error': 'Invalid action'})

@app.route('/teacher/change_password', methods=['GET', 'POST'])
@login_required
def teacher_change_password():
    if current_user.role != 'teacher': 
        if request.method == 'POST':
            return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        current_pw = request.form.get('current_password')
        new_pw = request.form.get('new_password')
        
        if not check_password_hash(current_user.password, current_pw):
            return jsonify({'success': False, 'error': 'Incorrect current password.'})
            
        import re
        if len(new_pw) < 8 or not re.search('[a-zA-Z]', new_pw) or not re.search('[0-9]', new_pw):
            return jsonify({'success': False, 'error': 'New password must be at least 8 characters and contain both letters and numbers.'})
            
        current_user.password = generate_password_hash(new_pw)
        current_user.password_updated_at = datetime.now()
        db.session.commit()
        
        log_activity(current_user.username, current_user.role, "Changed Own Password", "Authentication")
        return jsonify({'success': True, 'msg': 'Password updated successfully!'})
        
    return render_template('teacher_password.html')

@app.route('/admin/create_user', methods=['POST'])
@login_required
def admin_create_user():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return jsonify({'success': False, 'error': 'Unauthorized. Only Admins can create user accounts.'}), 403
        
    username = request.form.get('username', '').strip()
    role = request.form.get('role')
    password_mode = request.form.get('password_mode', 'auto')
    password = request.form.get('password', '').strip()
    section_id = request.form.get('section_id')
    teacher_dept = request.form.get('teacher_dept', 'JHS')
    
    if not username:
        return jsonify({'success': False, 'error': 'Username is required.'}), 400
        
    if role not in ['admin', 'admin_jhs', 'admin_shs', 'teacher', 'student']:
        return jsonify({'success': False, 'error': 'Invalid role choice.'}), 400
        
    user_dept = current_user_department()
    if user_dept != 'ALL':
        if role == 'admin':
            return jsonify({'success': False, 'error': 'Only Super Admin can create a Super Admin account.'}), 403
        if role.startswith('admin_') and role != f'admin_{user_dept.lower()}':
            return jsonify({'success': False, 'error': f'Unauthorized to create {role} account.'}), 403
        if role == 'teacher' and teacher_dept != user_dept:
            return jsonify({'success': False, 'error': f'Unauthorized to create Teacher for {teacher_dept}.'}), 403
        
    # Check duplicate username
    existing = User.query.filter_by(username=username).first()
    if existing:
        return jsonify({'success': False, 'error': f"Username '{username}' is already taken."}), 400
        
    if password_mode == 'auto':
        password = get_default_password()
    else:
        if not password:
            return jsonify({'success': False, 'error': 'Password is required for manual mode.'}), 400
        import re
        if len(password) < 8 or not re.search('[a-zA-Z]', password) or not re.search('[0-9]', password):
            return jsonify({'success': False, 'error': 'Password must be at least 8 characters and contain both letters and numbers.'}), 400
            
    try:
        related_id = None
        
        if role == 'teacher':
            # Create corresponding Teacher record
            teacher = Teacher(
                name=username,
                department=teacher_dept,
                grade_levels='7',
                max_hours_per_day=0,
                stay_window_hours=0,
                is_master=False,
                handle_sec_a=False,
                preferred_days='Mon-Fri',
                subjects=''
            )
            db.session.add(teacher)
            db.session.flush() # get teacher.id
            related_id = teacher.id
            
        elif role == 'student':
            if section_id:
                related_id = int(section_id)
            else:
                first_section = Section.query.first()
                if first_section:
                    related_id = first_section.id
                else:
                    # Create placeholder section
                    sec = Section(name=f"{username}_Sec", department="JHS", grade_level="7", adviser_id=None, room_id=None)
                    db.session.add(sec)
                    db.session.flush()
                    related_id = sec.id
                    
        new_user = User(
            username=username,
            password=generate_password_hash(password),
            role=role,
            related_id=related_id,
            is_active=True
        )
        db.session.add(new_user)
        db.session.commit()
        
        # Log this user creation activity
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"Created User Account: {username} ({role.capitalize()})",
            module='Users'
        )
        
        return jsonify({
            'success': True,
            'msg': f"User account successfully created for {username}!",
            'username': username,
            'role': role,
            'user_id': new_user.id
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': f"Failed to create user: {str(e)}"}), 500

@app.route('/admin/users/edit/<int:user_id>', methods=['POST'])
@login_required
def admin_edit_user(user_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return jsonify({'success': False, 'error': 'Unauthorized access. Only administrators can edit usernames.'}), 403
        
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'error': 'User account not found.'}), 404
        
    if user.username == 'super':
        return jsonify({'success': False, 'error': 'The permanent super admin account cannot be renamed.'}), 403
        
    # Restriction: Regular Admin cannot edit Super Admin accounts
    if getattr(user, 'is_super_admin', False) and not current_user.is_super_admin:
        return jsonify({'success': False, 'error': 'Unauthorized. Regular administrators cannot edit Super Admin accounts.'}), 403
        
    new_username = request.form.get('username', '').strip()
    if not new_username:
        return jsonify({'success': False, 'error': 'New username cannot be empty.'}), 400
        
    old_username = user.username
    if new_username == old_username:
        return jsonify({'success': False, 'error': 'New username must be different.'}), 400
        
    # Check duplicate username
    existing = User.query.filter(User.username == new_username, User.id != user_id).first()
    if existing:
        return jsonify({'success': False, 'error': f"Username '{new_username}' is already taken."}), 400
        
    try:
        user.username = new_username
        
        # If the user is linked to a teacher, update the Teacher's name
        if user.role == 'teacher' and user.related_id:
            teacher = Teacher.query.get(user.related_id)
            if teacher:
                teacher.name = new_username
                
        db.session.commit()
        
        # Log this administrative edit activity
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"Edited User Account Username (Old: {old_username} -> New: {new_username})",
            module='Users'
        )
        
        return jsonify({
            'success': True,
            'msg': f"Username successfully updated from '{old_username}' to '{new_username}'!",
            'username': new_username,
            'user_id': user.id
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': f"Failed to update username: {str(e)}"}), 500

@app.route('/admin/users/delete/<int:user_id>', methods=['POST'])
@login_required
def admin_delete_user(user_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return jsonify({'success': False, 'error': 'Unauthorized access. Only administrators can delete accounts.'}), 403
        
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'error': 'User account not found.'}), 404
        
    if user.username == 'super':
        return jsonify({'success': False, 'error': 'The permanent super admin account cannot be deleted.'}), 403
        
    if user.id == current_user.id:
        return jsonify({'success': False, 'error': 'You cannot delete your own account.'}), 400
        
    # Restriction: Regular Admin cannot delete Super Admin accounts
    if getattr(user, 'is_super_admin', False) and not current_user.is_super_admin:
        return jsonify({'success': False, 'error': 'Unauthorized. Regular administrators cannot delete Super Admin accounts.'}), 403
        
    try:
        target_username = user.username
        
        # Soft delete: de-activate account
        user.is_active = False
        db.session.commit()
        
        # Log this administrative delete activity
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"Soft Deleted User Account: {target_username}",
            module='Users'
        )
        
        return jsonify({
            'success': True,
            'msg': f"User account '{target_username}' successfully deleted (deactivated).",
            'username': target_username,
            'user_id': user.id
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': f"Failed to delete user account: {str(e)}"}), 500

@app.route('/admin/activity_logs', methods=['GET'])
@login_required
def admin_activity_logs():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        abort(403)
        
    # Get filters
    date_filter = request.args.get('date_filter', '30') # default 30 days
    action_type = request.args.get('action_type', 'all')
    user_filter = request.args.get('user_filter', 'all')
    search_query = request.args.get('search', '').strip()
    
    # Base Query
    query = ActivityLog.query
    
    # Access control: Admin sees only their own; Super Admin sees all!
    if not current_user.is_super_admin:
        query = query.filter(ActivityLog.actor_username == current_user.username)
    else:
        if user_filter != 'all' and user_filter != '' and user_filter is not None:
            query = query.filter(ActivityLog.actor_username == user_filter)
            
    # Date filtering
    from datetime import timedelta
    now = datetime.now()
    if date_filter == '7':
        query = query.filter(ActivityLog.timestamp >= now - timedelta(days=7))
    elif date_filter == '30':
        query = query.filter(ActivityLog.timestamp >= now - timedelta(days=30))
    elif date_filter == '90':
        query = query.filter(ActivityLog.timestamp >= now - timedelta(days=90))
    
    # Action type filter
    if action_type != 'all' and action_type != '' and action_type is not None:
        query = query.filter(ActivityLog.action.ilike(f"%{action_type}%"))
        
    # Search query
    if search_query:
        query = query.filter(
            (ActivityLog.actor_username.ilike(f"%{search_query}%")) |
            (ActivityLog.action.ilike(f"%{search_query}%")) |
            (ActivityLog.module.ilike(f"%{search_query}%"))
        )
        
    logs = query.order_by(ActivityLog.timestamp.desc()).all()
    
    # Get all unique actors for the filter dropdown (Super Admin only)
    unique_users = []
    if current_user.is_super_admin:
        unique_users = [u[0] for u in db.session.query(ActivityLog.actor_username).distinct().all() if u[0]]
        unique_users.sort()
        
    return render_template('admin_activity_logs.html', 
                           logs=logs, 
                           unique_users=unique_users,
                           current_date_filter=date_filter,
                           current_action_type=action_type,
                           current_user_filter=user_filter,
                           search_query=search_query)


def get_global_schedule_bounds():
    """Returns the normalized absolute min_start (HH:MM) and max_end (HH:MM) across all shifts."""
    start_keys = ['jhs_am_start', 'jhs_pm_start', 'shs_start']
    end_keys = ['jhs_am_end', 'jhs_pm_end', 'shs_end']
    
    all_keys = start_keys + end_keys
    settings = {s.key: s.value for s in Setting.query.filter(Setting.key.in_(all_keys)).all()}
    
    # Defaults
    default_vals = {
        'jhs_am_start': '06:00', 'jhs_am_end': '12:45',
        'jhs_pm_start': '13:00', 'jhs_pm_end': '19:45',
        'shs_start': '07:00', 'shs_end': '17:00'
    }
    
    starts_m = []
    for k in start_keys:
        val = settings.get(k, default_vals.get(k))
        try:
            starts_m.append(time_to_min(val))
        except: continue
        
    ends_m = []
    for k in end_keys:
        val = settings.get(k, default_vals.get(k))
        try:
            ends_m.append(time_to_min(val))
        except: continue
            
    if not starts_m: starts_m = [time_to_min('06:00')]
    if not ends_m: ends_m = [time_to_min('19:45')]
        
    abs_min = min(starts_m)
    abs_max = max(ends_m)
    
    # Normalize to 5-minute grid (Floor start, Ceil end)
    norm_min = (abs_min // 5) * 5
    norm_max = ((abs_max + 4) // 5) * 5
    
    # Ensure at least one 5-min slot
    if norm_max <= norm_min:
        norm_max = norm_min + 5
        
    return min_to_time(norm_min), min_to_time(norm_max)

def get_section_shift(dept, grade_level, settings_dict):
    if dept == 'SHS':
        return 'FULL_DAY'
    
    gl = str(grade_level).upper().replace('GRADE', '').strip()
    is_am = settings_dict.get(f'jhs_am_grade_{gl}') in ['active', 'on']
    is_pm = settings_dict.get(f'jhs_pm_grade_{gl}') in ['active', 'on']
    
    if is_am and is_pm: return 'FULL_DAY'
    elif is_pm and not is_am: return 'PM'
    else: return 'AM'

def validate_room_assignment(room_id, incoming_section_id, incoming_shift, settings_dict):
    if not room_id:
        return True, ""
        
    room = Classroom.query.get(room_id)
    if room and room.room_type and room.room_type.strip().lower() in ['laboratory', 'lab']:
        return False, f"Room '{room.name}' is a Laboratory and cannot be assigned as a Homeroom/Base Room."
        
    existing_sections = Section.query.filter(Section.room_id == room_id).all()
    
    for existing in existing_sections:
        if incoming_section_id and existing.id == incoming_section_id:
            continue
            
        existing_shift = get_section_shift(existing.department, existing.grade_level, settings_dict)
        
        # Check if the blocking section is incomplete to provide a clear warning
        status_prefix = "an Incomplete section" if existing.data_status == 'Incomplete' else "a section"
        
        if incoming_shift == 'FULL_DAY' or existing_shift == 'FULL_DAY':
            return False, f"Room is blocked by {status_prefix} ({existing.name}). Please resolve manually." if existing.data_status == 'Incomplete' else f"Room is blocked by a FULL_DAY section ({existing.name})."
            
        if incoming_shift == existing_shift:
            return False, f"Room is already assigned to {status_prefix} ({existing.name}). Please resolve manually." if existing.data_status == 'Incomplete' else f"Room is already assigned to a {existing_shift} section ({existing.name})."
            
    return True, ""

def get_shift_bounds(dept, grade_level, settings_dict, day=None):
    """
    Returns (shift_start, shift_end) strings for the given department/grade.
    When `day` is provided, SHS special mode is checked for that specific day
    so the grid window reflects the actual special window instead of the normal one.
    Special mode ALWAYS takes priority over the normal SHS shift bounds.
    """
    import logging
    if dept == 'SHS':
        # [SHS ROUTING] Check special mode FIRST, before returning normal bounds
        shs_spec_enabled = settings_dict.get('shs_special_enabled') == 'yes'
        shs_spec_days    = settings_dict.get('shs_special_days', '').split(',')
        is_special_active = shs_spec_enabled and day is not None and day in shs_spec_days

        logging.info("[SHS ROUTING]")
        logging.info(f"  special_mode_active={is_special_active}")
        logging.info(f"  day={day}")
        logging.info(f"  shs_special_enabled raw='{settings_dict.get('shs_special_enabled', '<NOT SET>')}'")
        logging.info(f"  shs_special_days raw='{settings_dict.get('shs_special_days', '<NOT SET>')}'")

        if is_special_active:
            # Special Mode OVERRIDES normal SHS shift bounds
            spec_start = settings_dict.get('shs_special_start', '07:30')
            spec_end   = settings_dict.get('shs_special_end',   '15:30')
            logging.info(f"  shift_type_before=normal({settings_dict.get('shs_start','07:00')}-{settings_dict.get('shs_end','17:00')})")
            logging.info(f"  shift_type_after=SHS_SPECIAL_MODE({spec_start}-{spec_end})")
            return spec_start, spec_end
        else:
            normal_start = settings_dict.get('shs_start', '07:00')
            normal_end   = settings_dict.get('shs_end',   '17:00')
            logging.info(f"  shift_type_before=normal({normal_start}-{normal_end})")
            logging.info(f"  shift_type_after=normal({normal_start}-{normal_end}) [special mode not active]")
            return normal_start, normal_end
    else:
        gl = str(grade_level).upper().replace('GRADE', '').strip()
        # Recognize both 'active' (API) and 'on' (HTML Form) as truthy
        is_am = settings_dict.get(f'jhs_am_grade_{gl}') in ['active', 'on']
        is_pm = settings_dict.get(f'jhs_pm_grade_{gl}') in ['active', 'on']
        if is_pm and not is_am:
            return settings_dict.get('jhs_pm_start', '12:00'), settings_dict.get('jhs_pm_end', '18:00')
        else:
            return settings_dict.get('jhs_am_start', '06:00'), settings_dict.get('jhs_am_end', '12:00')

def get_all_active_schedules(run_ids=None):
    """Single Source of Truth: Returns all schedules for the given run_id(s) unconditionally with eager loading."""
    from sqlalchemy.orm import joinedload
    from models import TLEBatch, TLEBatchSection
    
    if run_ids is None:
        active_runs = get_visible_schedule_runs()
        if not active_runs: return []
        run_ids = [r.id for r in active_runs]
    elif not isinstance(run_ids, list):
        run_ids = [run_ids]
        
    return Schedule.query.options(
        joinedload(Schedule.section),
        joinedload(Schedule.teacher),
        joinedload(Schedule.room),
        joinedload(Schedule.subject),
        joinedload(Schedule.batch).joinedload(TLEBatch.sections).joinedload(TLEBatchSection.section)
    ).filter(Schedule.run_id.in_(run_ids)).all()

def get_entity_schedules(entity_id, view_type, run_id=None):
    """Abstracts direct Schedule table queries to provide a single data access path."""
    all_schedules = get_all_active_schedules(run_id)
        
    if view_type == 'teacher':
        return [s for s in all_schedules if s.teacher_id == entity_id]
    elif view_type == 'section':
        from models import TLEBatchSection, Section, TLEBatch
        b_secs = TLEBatchSection.query.filter_by(section_id=entity_id).all()
        b_ids = [bs.batch_id for bs in b_secs]
        
        if not b_ids:
            section = Section.query.get(entity_id)
            if section and section.grade_level:
                fallback_batches = TLEBatch.query.filter_by(grade_level=section.grade_level).all()
                b_ids = [b.id for b in fallback_batches]
                
        return [s for s in all_schedules if s.section_id == entity_id or (b_ids and s.batch_id in b_ids)]
    elif view_type == 'classroom':
        return [s for s in all_schedules if s.room_id == entity_id]
    return []

def get_schedule_grid_data(entity_id, view_type, schedules=None, run_id=None):
    """Unified transformation layer that automatically fetches and builds the grid."""
    if schedules is None:
        schedules = get_entity_schedules(entity_id, view_type, run_id=run_id)
    g_start, g_end = get_global_schedule_bounds()
    return prepare_schedule_grid(entity_id, view_type, schedules, force_start=g_start, force_end=g_end)

DAY_MAP = {
    "monday": "Mon", "tuesday": "Tue", "wednesday": "Wed", "thursday": "Thu", "friday": "Fri", "saturday": "Sat", "sunday": "Sun",
    "mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"
}

def normalize_day(d):
    if not d: return ""
    return DAY_MAP.get(d.strip().lower(), d.strip())

def prepare_schedule_grid(entity_id, view_type, schedules, force_start=None, force_end=None, mock_context=None):
    # Data Adapter logic: Synchronize schedule base by pre-filtering global lists down to entity-specific schedules
    global_schedules = schedules or []
    if schedules is not None:
        if view_type == 'teacher':
            schedules = [s for s in global_schedules if (s.teacher_id is not None and int(s.teacher_id) == int(entity_id)) or (s.teacher_id is None and getattr(s.section, 'adviser_id', None) == int(entity_id))]
        elif view_type == 'section':
            if mock_context and 'tle_batches' in mock_context:
                b_ids = []
                for batch in mock_context['tle_batches'].values():
                    if hasattr(batch, 'sections'):
                        for bs in batch.sections:
                            if int(bs.section_id) == int(entity_id):
                                b_ids.append(batch.id)
            else:
                from models import TLEBatchSection
                b_secs = TLEBatchSection.query.filter_by(section_id=entity_id).all()
                b_ids = [bs.batch_id for bs in b_secs]
            schedules = [s for s in global_schedules if (s.section_id is not None and int(s.section_id) == int(entity_id)) or (s.batch_id in b_ids)]
        elif view_type == 'classroom':
            schedules = [s for s in global_schedules if s.room_id is not None and int(s.room_id) == int(entity_id)]
    # Fetch active days from settings
    active_days_setting = Setting.query.filter_by(key='active_days').first()
    if active_days_setting:
        raw_days = active_days_setting.value.split(',')
    else:
        raw_days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    days = [normalize_day(d) for d in raw_days if normalize_day(d)]
        
    settings_dict = {s.key: s.value for s in Setting.query.all()}

    abs_min_m = time_to_min('18:00')
    abs_max_m = time_to_min('06:00')
    
    entity_shift_s = '06:00'
    entity_shift_e = '18:00'
    
    # Determine department contexts for break rules
    has_jhs, has_shs = False, False
    if view_type == 'teacher':
        teacher = (mock_context.get('teachers', {}).get(int(entity_id)) if mock_context else Teacher.query.get(entity_id))
        if teacher:
            department = teacher.department or ''
            has_jhs = 'JHS' in department
            has_shs = 'SHS' in department
    elif view_type == 'section':
        section = (mock_context.get('sections', {}).get(int(entity_id)) if mock_context else Section.query.get(entity_id))
        if section:
            has_jhs = section.department == 'JHS'
            has_shs = section.department == 'SHS'
    elif view_type == 'classroom':
        classroom = (mock_context.get('classrooms', {}).get(int(entity_id)) if mock_context else Classroom.query.get(entity_id))
        assigned_sec_ids = {s.section_id for s in (schedules or []) if s.section_id is not None}
        has_jhs = any(s.batch_id is not None for s in (schedules or []))
        has_shs = False
        if assigned_sec_ids:
            assigned_depts = set()
            for sid in assigned_sec_ids:
                sec = (mock_context.get('sections', {}).get(int(sid)) if mock_context else Section.query.get(sid))
                if sec: assigned_depts.add(sec.department)
            if 'JHS' in assigned_depts: has_jhs = True
            if 'SHS' in assigned_depts: has_shs = True
        
        if not (has_jhs or has_shs):
            has_jhs = bool(classroom and classroom.building in ['JHS', 'Both'])
            has_shs = bool(classroom and classroom.building in ['SHS', 'Both'])
    else:
        has_jhs, has_shs = True, True
        
    if view_type == 'teacher':
        entity_schedules = [s for s in schedules if (s.teacher_id is not None and int(s.teacher_id) == int(entity_id)) or (s.teacher_id is None and getattr(s.section, 'adviser_id', None) == int(entity_id))]
        teacher = (mock_context.get('teachers', {}).get(int(entity_id)) if mock_context else Teacher.query.get(entity_id))
        break_times = []
        if teacher:
            if not entity_schedules:
                abs_min_m = time_to_min('06:00')
                abs_max_m = time_to_min('18:00')
                entity_shift_s = '06:00'
                entity_shift_e = '18:00'
            else:
                abs_min_m = time_to_min('23:59')
                abs_max_m = time_to_min('00:00')
                for sch in entity_schedules:
                    sch_s = time_to_min(sch.start_time)
                    sch_e = time_to_min(sch.end_time)
                    if sch_s < abs_min_m: abs_min_m = sch_s
                    if sch_e > abs_max_m: abs_max_m = sch_e
                
                entity_shift_s = min_to_time(abs_min_m)
                entity_shift_e = min_to_time(abs_max_m)
            
            assigned_grades = set()
            for sch in entity_schedules:
                if sch.section and sch.section.grade_level:
                    assigned_grades.add(str(sch.section.grade_level).upper().replace('GRADE', '').strip())
            for gl in assigned_grades:
                b_s = settings_dict.get(f'grade_{gl}_break_start')
                b_e = settings_dict.get(f'grade_{gl}_break_end')
                if b_s and b_e:
                    break_times.append((b_s, b_e))
                else:
                    if int(gl) <= 10:
                        is_pm = settings_dict.get(f"jhs_pm_grade_{gl}") in ['active', 'on']
                        is_am = settings_dict.get(f"jhs_am_grade_{gl}") in ['active', 'on']
                        prefix = 'jhs_pm' if (is_pm and not is_am) else 'jhs_am'
                        default_s = '15:00' if prefix == 'jhs_pm' else '09:00'
                        default_e = '15:30' if prefix == 'jhs_pm' else '09:30'
                        break_times.append((settings_dict.get(f'{prefix}_break_start', default_s), settings_dict.get(f'{prefix}_break_end', default_e)))
                    else:
                        break_times.append((settings_dict.get('shs_break_start', '09:30'), settings_dict.get('shs_break_end', '10:00')))
            if has_shs:
                l_s = settings_dict.get('shs_lunch_start', '12:00')
                l_e = settings_dict.get('shs_lunch_end', '13:00')
                break_times.append((l_s, l_e))
    elif view_type == 'section':
        raw_entity_schedules = []
        if section:
            if mock_context and 'tle_batches' in mock_context:
                b_ids = []
                for batch in mock_context['tle_batches'].values():
                    if hasattr(batch, 'sections'):
                        for bs in batch.sections:
                            if int(bs.section_id) == int(entity_id):
                                b_ids.append(batch.id)
                if not b_ids and getattr(section, 'grade_level', None):
                    fallback_batches = [b for b in mock_context['tle_batches'].values() if str(getattr(b, 'grade_level', '')) == str(section.grade_level)]
                    b_ids = [b.id for b in fallback_batches]
            else:
                from models import TLEBatchSection, TLEBatch
                b_secs = TLEBatchSection.query.filter_by(section_id=entity_id).all()
                b_ids = [bs.batch_id for bs in b_secs]
                
                if not b_ids and section.grade_level:
                    fallback_batches = TLEBatch.query.filter_by(grade_level=section.grade_level).all()
                    b_ids = [b.id for b in fallback_batches]
                
            for s in schedules:
                if (s.section_id is not None and int(s.section_id) == int(entity_id)) or (s.batch_id in b_ids):
                    raw_entity_schedules.append(s)
        else:
            raw_entity_schedules = [s for s in schedules if (s.section_id is not None and int(s.section_id) == int(entity_id))]
            
        # Pre-group TLE batch schedules into a unified object per day/time
        entity_schedules = []
        batch_groups = {}
        for sch in raw_entity_schedules:
            if sch.batch_id is not None:
                group_key = (sch.batch_id, sch.day_of_week, sch.start_time)
                if group_key not in batch_groups:
                    sch.concurrent_tle = [sch]
                    batch_groups[group_key] = sch
                    entity_schedules.append(sch)
                else:
                    batch_groups[group_key].concurrent_tle.append(sch)
            else:
                entity_schedules.append(sch)
        for key, rep_sch in batch_groups.items():
            rep_sch.concurrent_tle.sort(key=lambda x: x.subject.name)

        break_times = []
        if view_type == 'section':
            section = (mock_context.get('sections', {}).get(int(entity_id)) if mock_context else Section.query.get(entity_id))
            if not section: return {}
            department = section.department
            grade_level = section.grade_level
            title = f"{section.name} (Grade {section.grade_level})"
            
            abs_min_m = 24 * 60
            abs_max_m = 0
            for d in days:
                d_st, d_en = get_shift_bounds(section.department, section.grade_level, settings_dict, day=d)
                d_st_m = time_to_min(d_st)
                d_en_m = time_to_min(d_en)
                if d_st_m < abs_min_m: abs_min_m = d_st_m
                if d_en_m > abs_max_m: abs_max_m = d_en_m
            
            entity_shift_s = min_to_time(abs_min_m)
            entity_shift_e = min_to_time(abs_max_m)

            gl = str(section.grade_level).upper().replace('GRADE', '').strip()
            b_s = settings_dict.get(f'grade_{gl}_break_start')
            b_e = settings_dict.get(f'grade_{gl}_break_end')
            if b_s and b_e:
                break_times.append((b_s, b_e))
            else:
                if section.department == 'SHS':
                    break_times.append((settings_dict.get('shs_break_start', '09:30'), settings_dict.get('shs_break_end', '10:00')))
                else:
                    is_am = settings_dict.get(f"jhs_am_grade_{gl}") in ['active', 'on']
                    is_pm = settings_dict.get(f"jhs_pm_grade_{gl}") in ['active', 'on']
                    shift = 'PM' if (is_pm and not is_am) else 'AM'
                    prefix = 'jhs_am' if shift == 'AM' else 'jhs_pm'
                    default_s = '09:00' if shift == 'AM' else '15:00'
                    default_e = '09:30' if shift == 'AM' else '15:30'
                    break_times.append((settings_dict.get(f'{prefix}_break_start', default_s), settings_dict.get(f'{prefix}_break_end', default_e)))

            if section.department == 'SHS':
                l_s = settings_dict.get('shs_lunch_start', '12:00')
                l_e = settings_dict.get('shs_lunch_end', '13:00')
                break_times.append((l_s, l_e))
    elif view_type == 'classroom':
        entity_schedules = [s for s in schedules if s.room_id == entity_id]
        classroom = (mock_context.get('classrooms', {}).get(int(entity_id)) if mock_context else Classroom.query.get(entity_id))
        break_times = []
        
        # Determine room shift range from assignments
        assigned_sec_ids = {s.section_id for s in entity_schedules if s.section_id is not None}
        has_batch = any(s.batch_id is not None for s in entity_schedules)
        
        if assigned_sec_ids or has_batch:
            rm_min_m = time_to_min('18:00')
            rm_max_m = time_to_min('06:00')
            for sid in assigned_sec_ids:
                sec = (mock_context.get('sections', {}).get(int(sid)) if mock_context else Section.query.get(sid))
                if sec:
                    st, en = get_shift_bounds(sec.department, sec.grade_level, settings_dict)
                    st_m, en_m = time_to_min(st), time_to_min(en)
                    if st_m < rm_min_m: rm_min_m = st_m
                    if en_m > rm_max_m: rm_max_m = en_m
            abs_min_m, abs_max_m = rm_min_m, rm_max_m
        else:
            st, en = ('06:00', '12:00')
            if classroom and classroom.building == 'SHS':
                st, en = ('07:00', '17:00')
            abs_min_m, abs_max_m = time_to_min(st), time_to_min(en)
        
        entity_shift_s = min_to_time(abs_min_m)
        entity_shift_e = min_to_time(abs_max_m)

        # Break injection for Classroom view:
        # - `break_times` is used on non-special days (special-day logic handled below per-day).
        # - Previously, SHS breaks were included but JHS breaks were not, causing missing breaks for JHS classrooms.
        
        assigned_grades = set()
        for sch in entity_schedules:
            if sch.section and sch.section.grade_level:
                assigned_grades.add(str(sch.section.grade_level).upper().replace('GRADE', '').strip())
        for gl in assigned_grades:
            b_s = settings_dict.get(f'grade_{gl}_break_start')
            b_e = settings_dict.get(f'grade_{gl}_break_end')
            if b_s and b_e:
                break_times.append((b_s, b_e))
            else:
                if int(gl) <= 10:
                    is_pm = settings_dict.get(f"jhs_pm_grade_{gl}") in ['active', 'on']
                    is_am = settings_dict.get(f"jhs_am_grade_{gl}") in ['active', 'on']
                    prefix = 'jhs_pm' if (is_pm and not is_am) else 'jhs_am'
                    default_s = '15:00' if prefix == 'jhs_pm' else '09:00'
                    default_e = '15:30' if prefix == 'jhs_pm' else '09:30'
                    break_times.append((settings_dict.get(f'{prefix}_break_start', default_s), settings_dict.get(f'{prefix}_break_end', default_e)))
                else:
                    break_times.append((settings_dict.get('shs_break_start', '09:30'), settings_dict.get('shs_break_end', '10:00')))
        
        if has_shs:
            l_s = settings_dict.get('shs_lunch_start', '12:00')
            l_e = settings_dict.get('shs_lunch_end', '13:00')
            break_times.append((l_s, l_e))
    else:
        entity_schedules = schedules
        break_times = []
        abs_min_m = time_to_min('06:00')
        abs_max_m = time_to_min('18:00')
        entity_shift_s, entity_shift_e = '06:00', '18:00'

    # Expand entity_shift_s and entity_shift_e to encompass all actually scheduled slots
    # This prevents the Preview template from clipping schedules that start before or end after normal bounds (e.g. Special Extra Subjects like Homeroom)
    if view_type in ['section', 'classroom']:
        for sch in entity_schedules:
            sch_s = time_to_min(sch.start_time)
            sch_e = time_to_min(sch.end_time)
            if sch_s < abs_min_m: abs_min_m = sch_s
            if sch_e > abs_max_m: abs_max_m = sch_e
        
        entity_shift_s = min_to_time(abs_min_m)
        entity_shift_e = min_to_time(abs_max_m)

    if force_start is not None:
        abs_min_m = time_to_min(force_start)
    if force_end is not None:
        abs_max_m = time_to_min(force_end)

    # Ensure valid bounds (fallback to 6am-6pm if logic fails or bounds are equal)
    if abs_min_m >= abs_max_m:
        abs_min_m = time_to_min('06:00')
        abs_max_m = time_to_min('18:00')

    # 5. Build Final Time Slots
    # Consistently floor start and ceil end to 5-minute grid
    min_m = (abs_min_m // 5) * 5
    max_m = ((abs_max_m + 4) // 5) * 5
    
    if max_m <= min_m:
        max_m = min_m + 5
    
    time_slots = [min_to_time(m) for m in range(min_m, max_m, 5)]

    # [GRID VALIDATION] — Verification checkpoint: confirms grid covers all scheduled slots
    import logging as _grid_log
    _grid_start = min_to_time(min_m)
    _grid_end   = min_to_time(max_m)
    _shs_spec_en  = settings_dict.get('shs_special_enabled') == 'yes'
    _shs_spec_days= settings_dict.get('shs_special_days', '').split(',')
    _shs_spec_s   = settings_dict.get('shs_special_start', '07:30')
    _shs_spec_e   = settings_dict.get('shs_special_end',   '15:30')
    _covers_special = (
        time_to_min(_grid_start) <= time_to_min(_shs_spec_s) and
        time_to_min(_grid_end)   >= time_to_min(_shs_spec_e)
    ) if _shs_spec_en else True
    _grid_log.info("[GRID VALIDATION]")
    _grid_log.info(f"  grid_start={_grid_start}")
    _grid_log.info(f"  grid_end={_grid_end}")
    _grid_log.info(f"  shs_special_enabled={_shs_spec_en}")
    _grid_log.info(f"  shs_special_days={_shs_spec_days}")
    _grid_log.info(f"  shs_special_window={_shs_spec_s} to {_shs_spec_e}")
    _grid_log.info(f"  covers_special_window={_covers_special}")
    _grid_log.info(f"  total_slot_rows={len(time_slots)}")
    _grid_log.info(f"  view_type={view_type}")
    _grid_log.info(f"  PASS={_covers_special}")

    special_days_info = {}
    for d in days:
        d_info = []
        for dpt in ['JHS', 'SHS']:
            if settings_dict.get(f'{dpt.lower()}_special_enabled') == 'yes':
                spec_days = [normalize_day(sd) for sd in settings_dict.get(f'{dpt.lower()}_special_days', '').split(',')]
                if normalize_day(d) in spec_days:
                    if (dpt == 'JHS' and has_jhs) or (dpt == 'SHS' and has_shs):
                        d_info.append({
                            'type': dpt,
                            'start': settings_dict.get(f'{dpt.lower()}_special_start', ''),
                            'end': settings_dict.get(f'{dpt.lower()}_special_end', ''),
                            'dur': settings_dict.get(f'{dpt.lower()}_special_duration', ''),
                            'sub': settings_dict.get(f'{dpt.lower()}_special_extra_subject', '')
                        })
        if d_info:
            special_days_info[d] = d_info


    grid = {slot: {day: None for day in days} for slot in time_slots}
    multi_grid = {slot: {day: [] for day in days} for slot in time_slots}
    spans = {slot: {day: 1 for day in days} for slot in time_slots}
    occupied = {slot: {day: False for day in days} for slot in time_slots}
    break_ends = {slot: {day: None for day in days} for slot in time_slots}

    # Map break times to slots per day
    day_breaks = {d: set() for d in days}
    for d in days:
        current_breaks = []
        if view_type == 'section' and section:
            dept = section.department
            spec_enabled = settings_dict.get(f'{dept.lower()}_special_enabled') == 'yes'
            spec_days = [normalize_day(sd) for sd in settings_dict.get(f'{dept.lower()}_special_days', '').split(',')]
            is_special = spec_enabled and normalize_day(d) in spec_days
            
            if is_special:
                gl_clean = str(section.grade_level).upper().replace('GRADE', '').strip()
                b_s = settings_dict.get(f'grade_{gl_clean}_special_break_start')
                b_e = settings_dict.get(f'grade_{gl_clean}_special_break_end')
                if b_s and b_e:
                    current_breaks.append((b_s, b_e))
                else:
                    if dept == 'JHS':
                        is_am_sec = settings_dict.get(f"jhs_am_grade_{gl_clean}") in ['active', 'on']
                        is_pm_sec = settings_dict.get(f"jhs_pm_grade_{gl_clean}") in ['active', 'on']
                        sec_shift = 'PM' if (is_pm_sec and not is_am_sec) else 'AM'
                        prefix = 'jhs_am' if sec_shift == 'AM' else 'jhs_pm'
                        def_s = '08:40' if sec_shift == 'AM' else '14:40'
                        def_e = '09:10' if sec_shift == 'AM' else '15:10'
                        s_start = settings_dict.get(f'{prefix}_special_break_start', def_s)
                        s_end = settings_dict.get(f'{prefix}_special_break_end', def_e)
                        if s_start and s_end: current_breaks.append((s_start, s_end))
                    else:
                        s_s = settings_dict.get('shs_special_break_start', '09:30')
                        s_e = settings_dict.get('shs_special_break_end', '10:00')
                        current_breaks.append((s_s, s_e))
                
                if dept == 'SHS':
                    l_s = settings_dict.get('shs_special_lunch_start', '12:00')
                    l_e = settings_dict.get('shs_special_lunch_end', '13:00')
                    current_breaks.append((l_s, l_e))
            else:
                current_breaks = break_times
        else:
            # For teacher/room/admin views, we check if special mode is active for EITHER department on this day
            norm_d = normalize_day(d)
            j_sdays = [normalize_day(sd) for sd in settings_dict.get('jhs_special_days', '').split(',')]
            s_sdays = [normalize_day(sd) for sd in settings_dict.get('shs_special_days', '').split(',')]
            jhs_spec = settings_dict.get('jhs_special_enabled') == 'yes' and norm_d in j_sdays
            shs_spec = settings_dict.get('shs_special_enabled') == 'yes' and norm_d in s_sdays
            
            if jhs_spec or shs_spec:
                assigned_grades = set()
                for sch in entity_schedules:
                    if sch.section and sch.section.grade_level:
                        assigned_grades.add(str(sch.section.grade_level).upper().replace('GRADE', '').strip())
                for gl in assigned_grades:
                    if int(gl) <= 10 and jhs_spec:
                        b_s = settings_dict.get(f'grade_{gl}_special_break_start')
                        b_e = settings_dict.get(f'grade_{gl}_special_break_end')
                        if b_s and b_e:
                            current_breaks.append((b_s, b_e))
                        else:
                            is_pm = settings_dict.get(f"jhs_pm_grade_{gl}") in ['active', 'on']
                            is_am = settings_dict.get(f"jhs_am_grade_{gl}") in ['active', 'on']
                            prefix = 'jhs_pm' if (is_pm and not is_am) else 'jhs_am'
                            default_s = '14:40' if prefix == 'jhs_pm' else '08:40'
                            default_e = '15:10' if prefix == 'jhs_pm' else '09:10'
                            current_breaks.append((settings_dict.get(f'{prefix}_special_break_start', default_s), settings_dict.get(f'{prefix}_special_break_end', default_e)))
                    elif int(gl) > 10 and shs_spec:
                        b_s = settings_dict.get(f'grade_{gl}_special_break_start')
                        b_e = settings_dict.get(f'grade_{gl}_special_break_end')
                        if b_s and b_e:
                            current_breaks.append((b_s, b_e))
                        else:
                            current_breaks.append((settings_dict.get('shs_special_break_start', '09:30'), settings_dict.get('shs_special_break_end', '10:00')))
                
                if shs_spec and has_shs:
                    if settings_dict.get('shs_special_lunch_start') and settings_dict.get('shs_special_lunch_end'):
                        current_breaks.append((settings_dict['shs_special_lunch_start'], settings_dict['shs_special_lunch_end']))
                
                # If NOT in special mode for a department, we should still include its regular breaks
                assigned_grades = set()
                for sch in entity_schedules:
                    if sch.section and sch.section.grade_level:
                        assigned_grades.add(str(sch.section.grade_level).upper().replace('GRADE', '').strip())
                for gl in assigned_grades:
                    if int(gl) <= 10 and not jhs_spec:
                        b_s = settings_dict.get(f'grade_{gl}_break_start')
                        b_e = settings_dict.get(f'grade_{gl}_break_end')
                        if b_s and b_e:
                            current_breaks.append((b_s, b_e))
                        else:
                            is_pm = settings_dict.get(f"jhs_pm_grade_{gl}") in ['active', 'on']
                            is_am = settings_dict.get(f"jhs_am_grade_{gl}") in ['active', 'on']
                            prefix = 'jhs_pm' if (is_pm and not is_am) else 'jhs_am'
                            default_s = '15:00' if prefix == 'jhs_pm' else '09:00'
                            default_e = '15:30' if prefix == 'jhs_pm' else '09:30'
                            current_breaks.append((settings_dict.get(f'{prefix}_break_start', default_s), settings_dict.get(f'{prefix}_break_end', default_e)))
                    elif int(gl) > 10 and not shs_spec:
                        b_s = settings_dict.get(f'grade_{gl}_break_start')
                        b_e = settings_dict.get(f'grade_{gl}_break_end')
                        if b_s and b_e:
                            current_breaks.append((b_s, b_e))
                        else:
                            current_breaks.append((settings_dict.get('shs_break_start', '09:30'), settings_dict.get('shs_break_end', '10:00')))
                if not shs_spec and has_shs:
                    l_s = settings_dict.get('shs_lunch_start', '12:00')
                    l_e = settings_dict.get('shs_lunch_end', '13:00')
                    current_breaks.append((l_s, l_e))
            else:
                current_breaks = break_times
            
        for b_start, b_end in current_breaks:
            bs_m = time_to_min(b_start)
            be_m = time_to_min(b_end)
            for m in range(bs_m, be_m, 5):
                day_breaks[d].add(min_to_time(m))

    for sch in entity_schedules:
        start_m = time_to_min(sch.start_time)
        end_m = time_to_min(sch.end_time)
        num_slots = (end_m - start_m) // 5
        sch_slots = [min_to_time(start_m + (i * 5)) for i in range(num_slots)]
        
        if sch_slots:
            first_slot = sch_slots[0]
            norm_sch_day = normalize_day(sch.day_of_week)
            if first_slot in grid:
                if norm_sch_day in grid[first_slot]:
                    grid[first_slot][norm_sch_day] = sch
                    multi_grid[first_slot][norm_sch_day].append({'type': 'schedule', 'value': sch})
                    spans[first_slot][norm_sch_day] = len(sch_slots)
            for slot in sch_slots[1:]:
                if slot in occupied:
                    if norm_sch_day in occupied[slot]:
                        occupied[slot][norm_sch_day] = True
    
    # Mark breaks in the grid where NOT occupied by a class
    skip_breaks = False
    if view_type == 'classroom':
        cls_obj = locals().get('classroom')
        if cls_obj and cls_obj.building == 'Both':
            skip_breaks = True
            
    if not skip_breaks:
        for day in days:
            i = 0
            while i < len(time_slots):
                slot = time_slots[i]
                if slot in day_breaks[day] and grid[slot][day] is None and not occupied[slot][day]:
                    # Find how many consecutive break slots we have
                    start_idx = i
                    while i < len(time_slots) and time_slots[i] in day_breaks[day] and grid[time_slots[i]][day] is None and not occupied[time_slots[i]][day]:
                        i += 1
                    
                    num_slots = i - start_idx
                    if num_slots > 0:
                        first_slot = time_slots[start_idx]
                        norm_d = normalize_day(day)
                        s_sdays = [normalize_day(sd) for sd in settings_dict.get('shs_special_days', '').split(',')]
                        is_shs_special = (settings_dict.get('shs_special_enabled') == 'yes' and norm_d in s_sdays)
                        
                        if is_shs_special:
                            l_s = settings_dict.get('shs_special_lunch_start', '12:00')
                        else:
                            l_s = settings_dict.get('shs_lunch_start', '12:00')
                            
                        is_lunch = False
                        # Check if any slot in this block matches lunch start
                        for j in range(start_idx, i):
                            if time_slots[j] == l_s:
                                is_lunch = True
                                break
                        
                        grid[first_slot][day] = 'LUNCH' if is_lunch else 'BREAK'
                        multi_grid[first_slot][day].append({'type': 'break', 'value': 'LUNCH' if is_lunch else 'BREAK'})
                        spans[first_slot][day] = num_slots
                        for j in range(start_idx + 1, i):
                            occupied[time_slots[j]][day] = True
                else:
                    i += 1
                    
    slot_ranges = {slot: min_to_time(time_to_min(slot) + 5) for slot in time_slots}
    
    res = {
        'grid': grid,
        'multi_grid': multi_grid,
        'spans': spans,
        'occupied': occupied,
        'days': days,
        'time_slots': time_slots,
        'slot_ranges': slot_ranges,
        'break_ends': break_ends,
        'shift_start_m': time_to_min(entity_shift_s),
        'shift_end_m': time_to_min(entity_shift_e),
        'department': section.department if view_type == 'section' and section else (teacher.department if view_type == 'teacher' and teacher else (classroom.building if view_type == 'classroom' and classroom else 'Both')),
        'shs_lunch_start_m': time_to_min(settings_dict.get('shs_lunch_start', '12:00')),
        'shs_lunch_end_m': time_to_min(settings_dict.get('shs_lunch_end', '13:00')),
        'special_days_info': special_days_info
    }
    
    if view_type == 'teacher':
        special_subject_ids = []
        for key in ['jhs_special_extra_subject', 'shs_special_extra_subject']:
            s_setting = Setting.query.filter_by(key=key).first()
            if s_setting and s_setting.value.strip():
                subs = Subject.query.filter(Subject.name.ilike(s_setting.value.strip()), Subject.is_system == True).all()
                special_subject_ids.extend([s.id for s in subs])

        unique_sections = set()
        seen_keys = set()
        
        class HandledSectionWrapper:
            def __init__(self, name, grade_level, track):
                self.name = name
                self.grade_level = grade_level
                self.track = track
            def __repr__(self):
                return f"<HandledSectionWrapper {self.name}>"

        for s in schedules:
            if s.subject_id in special_subject_ids:
                continue
            if s.section:
                if s.section not in unique_sections:
                    unique_sections.add(s.section)
            elif s.batch_id is not None and s.batch and s.subject:
                key = (s.subject_id, s.batch_id)
                if key not in seen_keys:
                    seen_keys.add(key)
                    unique_sections.add(HandledSectionWrapper(
                        name=f"{s.subject.name} — {s.batch.name}",
                        grade_level=s.batch.grade_level,
                        track=None
                    ))
        res['assigned_sections'] = sorted(list(unique_sections), key=lambda x: x.name)
    elif view_type == 'classroom':
        res['assigned_sections'] = sorted(list({s.section for s in schedules if s.section}), key=lambda x: x.name)
        
    return res

def compress_grid_for_export(grid_data):
    days = grid_data['days']
    orig_time_slots = grid_data['time_slots']
    orig_grid = grid_data['grid']
    orig_spans = grid_data['spans']
    orig_multi_grid = grid_data.get('multi_grid', {})
    
    if not orig_time_slots:
        return grid_data
        
    boundaries = set()
    shift_s = grid_data['shift_start_m']
    shift_e = grid_data['shift_end_m']
    
    base_start = (shift_s // 60) * 60
    base_end = ((shift_e + 59) // 60) * 60
    
    dept = grid_data.get('department', 'Both')
    safe_dept = str(dept) if dept else ''
    is_jhs = 'JHS' in safe_dept and 'SHS' not in safe_dept
    l_s_m = grid_data.get('shs_lunch_start_m', 720)
    l_e_m = grid_data.get('shs_lunch_end_m', 780)
    
    # Hourly boundary injection has been removed to prevent micro-intervals
    # and fragmented time slots. Boundaries will now strictly follow explicit
    # schedule start and end times.
        
    min_occupied = shift_s
    max_occupied = shift_e
    for day in days:
        i = 0
        while i < len(orig_time_slots):
            slot = orig_time_slots[i]
            item = orig_grid[slot][day]
            
            if item is not None:
                start_m = time_to_min(slot)
                span = orig_spans[slot][day]
                end_m = start_m + span * 5
                
                # Only actual schedules (not placeholder strings) can extend the max_occupied and min_occupied boundaries
                if not isinstance(item, str):
                    if end_m > max_occupied:
                        max_occupied = end_m
                    if start_m < min_occupied:
                        min_occupied = start_m
                
                boundaries.add(start_m)
                boundaries.add(end_m)
                i += span
            else:
                i += 1
                
    boundaries = {b for b in boundaries if b >= min_occupied and b <= max_occupied}
    boundaries.add(min_occupied)
    boundaries.add(max_occupied)
    
    sorted_bounds = sorted(list(boundaries))
    new_time_slots = [min_to_time(m) for m in sorted_bounds[:-1]]
    new_slot_ranges = {min_to_time(sorted_bounds[i]): min_to_time(sorted_bounds[i+1]) for i in range(len(sorted_bounds)-1)}
    
    new_grid = {slot: {day: None for day in days} for slot in new_time_slots}
    new_multi_grid = {slot: {day: [] for day in days} for slot in new_time_slots}
    new_spans = {slot: {day: 1 for day in days} for slot in new_time_slots}
    new_occupied = {slot: {day: False for day in days} for slot in new_time_slots}
    
    for day in days:
        i = 0
        while i < len(orig_time_slots):
            slot = orig_time_slots[i]
            item = orig_grid[slot][day]
            
            if item is not None:
                start_m = time_to_min(slot)
                span = orig_spans[slot][day]
                end_m = start_m + span * 5
                
                if start_m >= max_occupied or end_m <= min_occupied:
                    i += span
                    continue
                    
                if end_m > max_occupied:
                    end_m = max_occupied
                if start_m < min_occupied:
                    start_m = min_occupied
                
                start_slot = min_to_time(start_m)
                
                new_start_idx = new_time_slots.index(start_slot)
                new_end_idx = sorted_bounds.index(end_m)
                new_span = new_end_idx - new_start_idx
                
                new_grid[start_slot][day] = item
                new_multi_grid[start_slot][day] = orig_multi_grid.get(slot, {}).get(day, [])
                new_spans[start_slot][day] = new_span
                
                for j in range(new_start_idx + 1, new_end_idx):
                    new_occupied[new_time_slots[j]][day] = True
                    
                i += span
            else:
                i += 1
                
    return {
        'grid': new_grid,
        'multi_grid': new_multi_grid,
        'spans': new_spans,
        'occupied': new_occupied,
        'days': days,
        'time_slots': new_time_slots,
        'slot_ranges': new_slot_ranges,
        'break_ends': grid_data.get('break_ends', {}),
        'shift_start_m': shift_s,
        'shift_end_m': shift_e,
        'special_days_info': grid_data.get('special_days_info', {}),
        'assigned_sections': grid_data.get('assigned_sections', [])
    }

def prepare_condensed_grid(entity_id, view_type, schedules, force_start=None, force_end=None, mock_context=None):
    g_start, g_end = get_global_schedule_bounds()
    # 1. Generate the standard reliable 5-minute grid
    standard_grid = prepare_schedule_grid(
        entity_id, 
        view_type, 
        schedules, 
        force_start=force_start or g_start, 
        force_end=force_end or g_end,
        mock_context=mock_context
    )
    # 2. Compress it purely for export formatting
    compressed = compress_grid_for_export(standard_grid)
    if view_type in ['classroom', 'teacher']:
        compressed['assigned_sections'] = sorted(list({s.section for s in schedules if s.section}), key=lambda x: x.name)
    return compressed

@app.route('/admin/export-audit', methods=['GET'])
@login_required
def export_data_audit():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    from audit_reports import generate_all_audits_zip
    from flask import send_file
    import datetime
    
    zip_buffer = generate_all_audits_zip()
    filename = f"scheduler_data_audit_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.zip"
    
    try:
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"DOWNLOAD_FILE: {filename}",
            module="Audit"
        )
    except Exception as e:
        app.logger.error(f"Failed to log audit download: {str(e)}")
    
    return send_file(
        zip_buffer,
        mimetype='application/zip',
        as_attachment=True,
        download_name=filename
    )

def has_missing_datasets():
    from models import Subject, Section, Teacher, Classroom
    if Subject.query.count() == 0: return True
    if Section.query.count() == 0: return True
    if Classroom.query.count() == 0: return True
    teachers = [t for t in Teacher.query.all() if t.name.lower() != 'tba']
    if len(teachers) == 0: return True
    return False

@app.route('/admin/schedule/validate', methods=['POST'])
@login_required
def admin_validate_dataset():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    if has_missing_datasets():
        return jsonify({'success': False, 'error': 'Scheduling cannot proceed because required data is missing. Please complete the setup.'}), 400
    try:
        from dataset_validator import run_validation
        result = run_validation()
        return jsonify({'success': True, 'report': result})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

from collections import defaultdict
@app.route('/admin/schedule/diagnostics', methods=['GET'])
@login_required
def admin_schedule_diagnostics():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    if has_missing_datasets():
        return jsonify({'error': 'Scheduling cannot proceed because required data is missing. Please complete the setup.'}), 400
    
    from scheduler import generate_schedule
    from models import Subject, Section, Teacher, Classroom
    
    initial_run_count = ScheduleRun.query.count()
    initial_sched_count = Schedule.query.count()
    initial_sub_count = Subject.query.count()
    initial_sec_count = Section.query.count()
    initial_room_count = Classroom.query.count()
    
    import logging
    logging.info(f"PRECHECK BEFORE: runs={initial_run_count}, scheds={initial_sched_count}, subs={initial_sub_count}, secs={initial_sec_count}, rooms={initial_room_count}")
    
    jhs_issues = []
    shs_issues = []
    
    # 1. Pre-Generation Dataset Validation (Treats dataset as source of truth)
    try:
        is_valid, jhs_issues, shs_issues, system_status = validate_dataset('all')
    except Exception as e:
        import logging
        logging.warning(f"Diagnostics safe handling encountered an issue: {e}")
        
    # 2. Post-Generation Validation (Observational only)
    try:
        active_departments = []
        active_runs = ScheduleRun.query.filter_by(is_active=True).all()
        if not active_runs:
            pass # No generated schedule, so just return the integrity checks
        else:
            # POST-GENERATION VALIDATION
            run_ids = [r.id for r in active_runs]
            all_scheds = Schedule.query.filter(Schedule.run_id.in_(run_ids)).all()
            from scheduler import get_expected_duration
            settings_dict = {s.key: s.value for s in Setting.query.all()}
            
            teacher_scheds = defaultdict(list)
            room_scheds = defaultdict(list)
            section_scheds = defaultdict(list)
            
            def time_to_min(t_str):
                h, m = map(int, t_str.split(':'))
                return h * 60 + m
                
            scheduled_sessions = defaultdict(list)
            for s in all_scheds:
                if s.teacher_id: teacher_scheds[(s.teacher_id, s.day_of_week)].append(s)
                if s.room_id: room_scheds[(s.room_id, s.day_of_week)].append(s)
                
                # Regular Section Placement
                if s.section_id: 
                    section_scheds[(s.section_id, s.day_of_week)].append(s)
                    if s.subject_id:
                        scheduled_sessions[(s.section_id, s.subject_id)].append(s)
                        
                # Batch Placement Fulfillment (TLE Specializations)
                if s.batch_id and s.batch:
                    for batch_sec in s.batch.sections:
                        section_scheds[(batch_sec.section_id, s.day_of_week)].append(s)
                        if s.subject_id:
                            scheduled_sessions[(batch_sec.section_id, s.subject_id)].append(s)
                            
            def check_overlaps(resource_dict, resource_type):
                issues = []
                for key, scheds in resource_dict.items():
                    res_id, day = key
                    scheds.sort(key=lambda x: time_to_min(x.start_time))
                    for i in range(len(scheds)-1):
                        s1, s2 = scheds[i], scheds[i+1]
                        e1 = time_to_min(s1.end_time)
                        s2_start = time_to_min(s2.start_time)
                        if e1 > s2_start:
                            sec_name = s1.section.name if s1.section else 'Unknown'
                            dept = s1.section.department if s1.section else 'Unknown'
                            gl = str(s1.section.grade_level) if s1.section else 'N/A'
                            tr = s1.section.track if s1.section else None
                            
                            issues.append({
                                'department': dept,
                                'subject': s1.subject.name if s1.subject else 'Unknown',
                                'section': sec_name,
                                'grade': gl,
                                'track': tr,
                                'type': f'{resource_type.title()} Overlap',
                                'level': 'FAILURE',
                                'confidence': 'A',
                                'confidence_label': 'Real Scheduler Outcome',
                                'hint': f'Overlap on {day} between {s1.start_time}-{s1.end_time} and {s2.start_time}-{s2.end_time}',
                                'suggestions': [],
                                'block_reason': f'{resource_type.title()} double booked',
                                'is_estimated': False,
                                'teacher': s1.teacher.name if s1.teacher else 'Unknown',
                                'day': day,
                                'mins': 0,
                                'max_mins': 0
                            })
                return issues
                
            jhs_issues.extend([i for i in check_overlaps(teacher_scheds, 'teacher') if i['department'] == 'JHS'])
            shs_issues.extend([i for i in check_overlaps(teacher_scheds, 'teacher') if i['department'] == 'SHS'])
            
            jhs_issues.extend([i for i in check_overlaps(room_scheds, 'room') if i['department'] == 'JHS'])
            shs_issues.extend([i for i in check_overlaps(room_scheds, 'room') if i['department'] == 'SHS'])
            
            jhs_issues.extend([i for i in check_overlaps(section_scheds, 'section') if i['department'] == 'JHS'])
            shs_issues.extend([i for i in check_overlaps(section_scheds, 'section') if i['department'] == 'SHS'])
            
            # Extract generated departments to isolate diagnostics and prevent false positives
            active_departments = [r.department for r in active_runs if r.department]
            # Missing Sessions & Duration Checks
            for sec in Section.query.all():
                # Diagnostics phase-isolation filter
                # Skips sections not targeted by the active run's generation phase
                if active_departments and sec.department not in active_departments:
                    continue
                    
                for sub in Subject.query.filter_by(department=sec.department).all():
                    if sec.department == 'SHS':
                        sec_track_str = sec.track.name if sec.track else ''
                        sub_track_str = ','.join([t.name for t in sub.tracks]) if sub.tracks else ''
                        if sec_track_str and sub_track_str:
                            reqs = [t.strip().upper() for t in sec_track_str.split(",")]
                            targets = [t.strip().upper() for t in sub_track_str.split(",")]
                            if not any(r in targets for r in reqs):
                                continue
                    gl_match = False
                    sub_gl = sub.grade_level
                    sec_gl = str(sec.grade_level).upper().replace("GRADE", "").strip()
                    if not sub_gl: gl_match = True
                    else:
                        targets = [str(g).upper().replace("GRADE", "").strip() for g in str(sub_gl).split(",") if g.strip()]
                        if "ALL JHS" in str(sub_gl).upper() and sec_gl in ["7", "8", "9", "10"]: gl_match = True
                        elif "ALL SHS" in str(sub_gl).upper() and sec_gl in ["11", "12"]: gl_match = True
                        elif any(sec_gl == t or (len(sec_gl) >= 1 and sec_gl in t) for t in targets): gl_match = True
                    
                    if gl_match:
                        req_meetings = sub.meetings_per_week or 0
                        if getattr(sub, 'requires_lab', False):
                            req_meetings = (getattr(sub, 'lecture_sessions', 0) or 0) + (getattr(sub, 'lab_sessions', 0) or 0)
                            
                        spec_extra_name = settings_dict.get(f'{sec.department.lower()}_special_extra_subject', '').strip()
                        if req_meetings == 0 and spec_extra_name and sub.name.strip() == spec_extra_name:
                            req_meetings = 1
                            
                        scheds = scheduled_sessions.get((sec.id, sub.id), [])
                        sch_count = len(scheds)
                        
                        if req_meetings > 0 and sch_count < req_meetings:
                            is_tle = getattr(sub, 'is_tle_specialization', False)
                            rca_triggered = False
                            
                            if is_tle:
                                from models import TLEBatch, TLEBatchSection
                                target_grades = system_status.get('tle_validation', {}).get('target_grades', [])
                                sec_grade = str(sec.grade_level).upper().replace("GRADE ", "").strip()
                                
                                if sec_grade in target_grades:
                                    all_tle_batches = TLEBatch.query.all()
                                    matching_batches = [b for b in all_tle_batches if str(b.grade_level).upper().replace("GRADE ", "").strip() == sec_grade]
                                    
                                    if not matching_batches:
                                        issue_type = 'TLE Batch Configuration Missing'
                                        issue_level = 'FAILURE'
                                        issue_hint = f'No TLE batches configured for Grade {sec_grade}. Scheduled {sch_count}/{req_meetings} sessions due to configuration failure.'
                                        block_reason = 'TLE Batch Configuration Missing'
                                        rca_triggered = True
                                    else:
                                        assigned = TLEBatchSection.query.filter_by(section_id=sec.id).first()
                                        if not assigned:
                                            issue_type = 'TLE Batch Mapping Issue'
                                            issue_level = 'FAILURE'
                                            issue_hint = f'Section {sec.name} is not mapped to any TLE batch. Scheduled {sch_count}/{req_meetings} sessions due to configuration failure.'
                                            block_reason = 'TLE Batch Mapping Issue'
                                            rca_triggered = True
                                        else:
                                            issue_type = 'TLE Batch Slot Deficiency'
                                            issue_level = 'WARNING'
                                            issue_hint = f'Batch lacks scheduling capacity or valid slots. Scheduled {sch_count}/{req_meetings} sessions due to configuration failure.'
                                            block_reason = 'TLE Batch Slot Deficiency'
                                            rca_triggered = True
                                            
                                    if rca_triggered:
                                        issue = {
                                            'department': sec.department,
                                            'subject': sub.name,
                                            'section': sec.name,
                                            'grade': str(sec.grade_level) if sec.grade_level else 'N/A',
                                            'track': sec.track.name if getattr(sec, 'track', None) else '',
                                            'type': issue_type,
                                            'level': issue_level,
                                            'confidence': 'A',
                                            'confidence_label': 'Root Cause Analysis',
                                            'hint': issue_hint,
                                            'suggestions': [],
                                            'block_reason': block_reason,
                                            'is_estimated': False,
                                            'teacher': 'N/A',
                                            'day': 'Multiple',
                                            'mins': req_meetings,
                                            'max_mins': sch_count
                                        }
                                        if sec.department == 'JHS': jhs_issues.append(issue)
                                        else: shs_issues.append(issue)
                                        
                            if not rca_triggered:
                                issue = {
                                    'department': sec.department,
                                    'subject': sub.name,
                                    'section': sec.name,
                                    'grade': str(sec.grade_level) if sec.grade_level else 'N/A',
                                    'track': sec.track.name if getattr(sec, 'track', None) else '',
                                    'type': 'Missing Sessions',
                                    'level': 'WARNING',
                                    'confidence': 'A',
                                    'confidence_label': 'Real Scheduler Outcome',
                                    'hint': f'Scheduled {sch_count} meeting(s) out of {req_meetings} required.',
                                    'suggestions': [],
                                    'block_reason': f'Missing {req_meetings - sch_count} meeting(s)',
                                    'is_estimated': False,
                                    'teacher': 'N/A',
                                    'day': 'Multiple',
                                    'mins': req_meetings,
                                    'max_mins': sch_count
                                }
                                if sec.department == 'JHS': jhs_issues.append(issue)
                                else: shs_issues.append(issue)
                            
                        for s in scheds:
                            act_dur = time_to_min(s.end_time) - time_to_min(s.start_time)
                            exp_dur = get_expected_duration(sec.department, sub.duration_mins, s.day_of_week, settings_dict)
                            if exp_dur and act_dur < exp_dur:
                                issue = {
                                    'department': sec.department,
                                    'subject': sub.name,
                                    'section': sec.name,
                                    'grade': str(sec.grade_level) if sec.grade_level else 'N/A',
                                    'track': sec.track.name if sec.track else '',
                                    'type': 'Short Session',
                                    'level': 'WARNING',
                                    'confidence': 'A',
                                    'confidence_label': 'Real Scheduler Outcome',
                                    'hint': f'Meeting on {s.day_of_week} was {act_dur}m, expected {exp_dur}m.',
                                    'suggestions': [],
                                    'block_reason': f'Short by {exp_dur - act_dur} min',
                                    'is_estimated': False,
                                    'teacher': s.teacher.name if s.teacher else 'Unknown',
                                    'day': s.day_of_week,
                                    'mins': exp_dur,
                                    'max_mins': act_dur
                                }
                                if sec.department == 'JHS': jhs_issues.append(issue)
                                else: shs_issues.append(issue)

    except Exception as e:
        import logging
        logging.error(f"Diagnostics error: {e}")
        return jsonify({'error': f'Diagnostics Failed: {str(e)}'}), 500

    def get_status(issues):
        has_failure = any(i['level'] == 'FAILURE' for i in issues)
        has_adaptation = any(i['level'] in ['ADAPTATION', 'WARNING'] for i in issues)
        if has_failure: return 'NOT OK'
        if has_adaptation: return 'WARNING'
        return 'OK'

    jhs_status = get_status(jhs_issues)
    shs_status = get_status(shs_issues)
    
    user_dept = current_user_department()
    
    if user_dept == 'JHS':
        overall_status = jhs_status
    elif user_dept == 'SHS':
        overall_status = shs_status
    else:
        overall_status = 'OK'
        if jhs_status == 'NOT OK' or shs_status == 'NOT OK':
            overall_status = 'NOT OK'
        elif jhs_status == 'WARNING' or shs_status == 'WARNING':
            overall_status = 'WARNING'

    return jsonify({
        'success': True,
        'jhs_status': jhs_status,
        'shs_status': shs_status,
        'overall_status': overall_status,
        'jhs_issues': jhs_issues,
        'shs_issues': shs_issues,
        'system_status': system_status if 'system_status' in locals() else {},
        'jhs_generated': 'JHS' in active_departments if 'active_departments' in locals() else False,
        'shs_generated': 'SHS' in active_departments if 'active_departments' in locals() else False,
    })

@app.route('/admin/schedule/reset', methods=['POST'])
@login_required
def admin_reset_schedule():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    if has_missing_datasets():
        return jsonify({'error': 'Scheduling cannot proceed because required data is missing. Please complete the setup.'}), 400
    
    global scheduler_status
    if scheduler_status.get('running', False):
        return jsonify({'error': 'Cannot reset while generation is in progress.'}), 400
        
    try:
        data = request.get_json() or {}
        phase = data.get('phase', 'all').lower()
        if phase not in ['jhs', 'shs']:
            return jsonify({'error': 'Invalid phase specified.'}), 400

        # Enforce Role Scope
        if current_user.role == 'admin_jhs' and phase != 'jhs':
            return jsonify({'error': 'Unauthorized. You can only reset JHS schedule.'}), 403
        if current_user.role == 'admin_shs' and phase != 'shs':
            return jsonify({'error': 'Unauthorized. You can only reset SHS schedule.'}), 403

        # Get active run scoped to department
        ScheduleRun.query.filter_by(is_active=True, department=phase.upper()).update({'is_active': False})
        
        # We delete all schedules but preserve ScheduleRun metadata
        # (REMOVED Schedule.query.delete() TO PRESERVE HISTORICAL SCHEDULES)
        
        # Add to audit trail
        audit = ActivityLog(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"Reset Schedules: Permanently deleted {phase.upper()} schedule assignments but preserved run history.",
            module="Schedule"
        )
        db.session.add(audit)
        
        db.session.commit()
        return jsonify({'success': True, 'message': f'{phase.upper()} schedule has been reset successfully.'})
    except Exception as e:
        db.session.rollback()
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/admin/schedule/generate', methods=['POST'])
@login_required
def admin_generate_schedule():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: 
        return jsonify({'error': 'Unauthorized'}), 403
    
    data = request.get_json() or {}
    phase = data.get('phase', 'all').lower()

    if current_user.role == 'admin_jhs' and phase != 'jhs':
        return jsonify({'error': 'Unauthorized. You can only generate JHS schedule.'}), 403
    if current_user.role == 'admin_shs' and phase != 'shs':
        return jsonify({'error': 'Unauthorized. You can only generate SHS schedule.'}), 403
    if has_missing_datasets():
        return jsonify({'error': 'Scheduling cannot proceed because required data is missing. Please complete the setup.'}), 400
    
    
    global scheduler_status
    if scheduler_status['running']:
        return jsonify({'error': 'Generation already in progress.'}), 400
        
    # Pre-generation validation (phase-aware)
    missing_entities = []
    
    sec_q = Section.query
    sub_q = Subject.query.filter_by(is_system=False)
    
    if phase == 'jhs':
        sec_q = sec_q.filter_by(department='JHS')
        sub_q = sub_q.filter_by(department='JHS')
    elif phase == 'shs':
        sec_q = sec_q.filter_by(department='SHS')
        sub_q = sub_q.filter_by(department='SHS')
        
    if not any(t.name.lower() != 'tba' for t in Teacher.query.all()):
        missing_entities.append('Teachers')
    if sec_q.count() == 0:
        prefix = f"{phase.upper()} " if phase != 'all' else ""
        missing_entities.append(f"{prefix}Sections")
    if sub_q.count() == 0:
        prefix = f"{phase.upper()} " if phase != 'all' else ""
        missing_entities.append(f"{prefix}Subjects")
    if Classroom.query.count() == 0:
        missing_entities.append('Classrooms')
        
    if missing_entities:
        error_msg = f"Cannot generate schedule: missing required scheduling data. Please add {', '.join(missing_entities)} before generating a schedule."
        return jsonify({'error': error_msg, 'code': 'INVALID_RUN_CONFIGURATION'}), 400
        
    # Pre-Generation Integrity Gate
    is_valid, jhs_issues, shs_issues, system_status = validate_dataset(phase)
    if not is_valid:
        failed_issues = [i for i in jhs_issues + shs_issues if i['level'] == 'FAILURE']
        error_msgs = [f"[{i.get('department', 'Unknown')}] {i.get('type', 'Error')} - {i.get('block_reason', 'Unknown reason')}" for i in failed_issues[:3]]
        if len(failed_issues) > 3:
            error_msgs.append(f"...and {len(failed_issues) - 3} more errors.")
        return jsonify({
            'error': f"Dataset Integrity Check Failed. Please fix these issues in the diagnostics page before scheduling: {', '.join(error_msgs)}",
            'code': 'DATASET_INTEGRITY_FAILURE'
        }), 400
        
    phase_map = {
        'jhs': 'JHS Schedule',
        'shs': 'SHS Schedule',
        'all': 'Full Regeneration'
    }
    action_str = f"Initiated {phase_map.get(phase, phase.upper())}"
    
    log_activity(
        actor_username=current_user.username,
        role=current_user.role,
        action=action_str,
        module='Schedule'
    )

    actor_username = current_user.username
    actor_role = current_user.role

    def run_wrapper(app_context, phase):
        with app_context:
            try:
                # --- PRE-GENERATION CLEANUP ---
                # (Removed cleanup to preserve historical schedule generations, 
                # scheduler.py will handle making the old runs inactive)
                # ------------------------------

                global scheduler_status
                scheduler_status['running'] = True
                scheduler_status['progress'] = 0
                scheduler_status['phase'] = phase
                scheduler_status['message'] = f'Starting {phase.upper()} AI engine...'
                scheduler_status['cancel_requested'] = False
                
                from scheduler import generate_schedule
                
                def progress_cb(p, m):
                    if p is not None:
                        scheduler_status['progress'] = p
                    if ' | ' in m:
                        parts = m.split(' | ')
                        scheduler_status['message'] = parts[0]
                        for part in parts[1:]:
                            if ':' in part:
                                key, val = part.split(':')
                                scheduler_status[key] = val
                    else:
                        scheduler_status['message'] = m
                
                def stop_check():
                    return scheduler_status.get('cancel_requested', False)
                
                success, duration, conflicts, reason, diag_report = generate_schedule(
                    phase=phase,
                    commit=True,
                    mode='GENERATION',
                    progress_callback=progress_cb, 
                    stop_check=stop_check
                )
                scheduler_status['diagnostic_report'] = diag_report
                
                # Success is determined by the scheduler's curriculum-audit completeness
                # check. The scheduler returns True only when every required session has
                # been placed. Do NOT override this with a conflict-count threshold.
                actual_success = success if not stop_check() else False
                
                if actual_success:
                    # Update the official generation timestamp
                    now_str = datetime.now().strftime('%B %d, %Y %I:%M %p')
                    ls_time = Setting.query.filter_by(key='last_setup_time').first()
                    if ls_time: ls_time.value = now_str
                    else: db.session.add(Setting(key='last_setup_time', value=now_str))
                    db.session.commit()

                if stop_check():
                    log_activity(
                        actor_username=actor_username,
                        role=actor_role,
                        action=f"Cancelled {phase_map.get(phase, phase.upper())}",
                        module='Schedule'
                    )

                scheduler_status['last_result'] = {
                    'success': actual_success,
                    'duration': duration,
                    'conflicts': conflicts,
                    'reason': reason,
                    'is_partial': (conflicts > 0 and not stop_check()),
                    'is_cancelled': stop_check()
                }
            except Exception as e:
                scheduler_status['message'] = f"Error: {str(e)}"
                scheduler_status['last_result'] = {'success': False, 'reason': str(e)}
            finally:
                scheduler_status['running'] = False
    # Start thread with app context
    thread = threading.Thread(target=run_wrapper, args=(app.app_context(), phase))
    thread.start()
    
    return jsonify({'success': True, 'msg': f'Generation for {phase.upper()} started.'})

@app.route('/admin/teacher/toggle_hybrid/<int:id>', methods=['POST'])
@login_required
def admin_teacher_toggle_hybrid(id):
    if current_user.role not in ['admin', 'admin_jhs']: return jsonify({'error': 'Unauthorized'}), 403
    teacher = Teacher.query.get_or_404(id)
    teacher.is_hybrid = not teacher.is_hybrid
    db.session.commit()
    return jsonify({
        'success': True, 
        'is_hybrid': teacher.is_hybrid,
        'msg': f"Teacher {teacher.name} is now {'Hybrid' if teacher.is_hybrid else 'Standard'}."
    })

@app.route('/admin/schedule/cancel', methods=['POST'])
@login_required
def admin_cancel_schedule():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    global scheduler_status
    if scheduler_status['running']:
        scheduler_status['cancel_requested'] = True
        scheduler_status['message'] = 'Stopping engine...'
        return jsonify({'success': True, 'msg': 'Cancellation requested.'})
    return jsonify({'error': 'No generation in progress.'}), 400

@app.route('/admin/schedule/status')
@login_required
def admin_schedule_status():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return jsonify({'error': 'Unauthorized'}), 403
    return jsonify(scheduler_status)

@app.route('/admin/setup', methods=['GET'])
@login_required
def admin_setup():
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    
    settings = {s.key: s.value for s in Setting.query.all()}
    # Consistent sorting for the generation view
    sections = filter_queryset_by_department(Section.query, Section).all()
    sections.sort(key=lambda x: (str(x.department or ""), natural_sort_key(str(x.grade_level)), natural_sort_key(x.name)))
    teachers = [t for t in filter_queryset_by_department(Teacher.query, Teacher).all() if t.name.lower() != 'tba']
    teachers.sort(key=lambda x: (str(x.department or ""), natural_sort_key(x.name)))
    classrooms = filter_queryset_by_department(Classroom.query, Classroom).all()
    classrooms.sort(key=lambda x: (str(x.building or ""), natural_sort_key(x.name)))
    
    # Pre-calculate unique grade levels for grouping in templates
    jhs_grades = sorted(list(set(s.grade_level for s in sections if s.department == 'JHS')), key=natural_sort_key)
    shs_grades = sorted(list(set(s.grade_level for s in sections if s.department == 'SHS')), key=natural_sort_key)
    
    active_runs = ScheduleRun.query.filter_by(is_active=True).all()
    run_ids = [r.id for r in active_runs]
    schedules = get_all_active_schedules(run_ids) if run_ids else []
    active_run = active_runs[0] if active_runs else None
    
    class RunUIWrapper:
        def __init__(self, run):
            self.id = run.id
            self.created_at = run.created_at
            self.duration = run.duration
            self.conflicts = run.conflicts
            self.conflict_log = run.conflict_log
            self.is_active = run.is_active
            self.schedules = run.schedules
            self.department = run.department
            self.has_snapshot = bool(run.master_data_snapshot)

    raw_runs = ScheduleRun.query.order_by(ScheduleRun.id.desc()).all()
    runs = [RunUIWrapper(r) for r in raw_runs]
    
    # Global bounds for consistent timetable display
    g_start, g_end = get_global_schedule_bounds()
    
    section_grids = {s.id: prepare_condensed_grid(s.id, 'section', schedules, force_start=g_start, force_end=g_end) for s in sections}
    teacher_grids = {t.id: prepare_condensed_grid(t.id, 'teacher', schedules, force_start=g_start, force_end=g_end) for t in teachers}
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    room_grids = {r.id: get_classroom_shift_grids(r, schedules, settings_dict, is_condensed=True, default_force_start=g_start, default_force_end=g_end) for r in classrooms}

    pub_setting = Setting.query.filter_by(key='schedules_published').first()
    is_schedules_published = (pub_setting.value == 'true') if pub_setting else False

    subjects = Subject.query.all()

    return render_template('admin_setup.html', settings=settings, 
                           sections=sections, teachers=teachers, classrooms=classrooms, subjects=subjects,
                           jhs_grades=jhs_grades, shs_grades=shs_grades,
                           is_schedules_published=is_schedules_published,
                           section_grids=section_grids, teacher_grids=teacher_grids, room_grids=room_grids,
                           runs=runs, active_run=active_run)

@app.route('/admin/schedule/restore/<int:run_id>', methods=['POST'])
@login_required
def restore_schedule(run_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']: return redirect(url_for('index'))
    run_to_restore = ScheduleRun.query.get_or_404(run_id)
    
    if run_to_restore.conflicts > 0:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Cannot restore an incomplete or failed schedule generation.'})
        flash('Cannot restore an incomplete or failed schedule generation.', 'error')
        return redirect(url_for('admin_setup'))
    
    if run_to_restore.department:
        ScheduleRun.query.filter_by(department=run_to_restore.department, is_active=True).update({ScheduleRun.is_active: False})
    else:
        ScheduleRun.query.update({ScheduleRun.is_active: False})
        
    run_to_restore.is_active = True
    db.session.commit()
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'msg': 'Schedule restored successfully!'})
        
    flash('Previous schedule restored and set as active.')
    return redirect(url_for('admin_setup'))

@app.route('/teacher')
@login_required
def teacher_dashboard():
    if current_user.role != 'teacher': return redirect(url_for('index'))
    teacher = None
    if getattr(current_user, 'related_id', None):
        teacher = Teacher.query.get(current_user.related_id)
        
    grid_data = None
    advisees = []
    
    active_runs, active_runs_actual, is_published = get_visible_schedule_runs(include_raw=True)
    
    if teacher and active_runs:
        try:
            grid_data = get_schedule_grid_data(teacher.id, 'teacher')
            if grid_data: grid_data = compress_grid_for_export(grid_data)
            advisees = Section.query.filter_by(adviser_id=teacher.id).all()
            settings_dict = {s.key: s.value for s in Setting.query.all()}
            for adv in advisees:
                adv.shift = get_section_shift(adv.department, adv.grade_level, settings_dict)
        except Exception as e:
            print(f"Error preparing teacher grid: {e}")
            grid_data = None
        
    teacher_load = 0
    school_days = 5
    if teacher:
        active_days_setting = Setting.query.filter_by(key='active_days').first()
        if active_days_setting:
            school_days = len(active_days_setting.value.split(','))
        
        if active_runs:
            schedules = get_entity_schedules(teacher.id, 'teacher')
            for sch in schedules:
                teacher_load += sch.subject.duration_mins

    if active_runs_actual:
        if is_published:
            last_setup_time = max(r.created_at for r in active_runs_actual).strftime('%B %d, %Y %I:%M %p')
        else:
            last_setup_time = "Schedule not yet published"
    else:
        last_setup_time = "Not yet generated"

    return render_template('teacher_dashboard.html', teacher=teacher, grid_data=grid_data, advisees=advisees, last_setup_time=last_setup_time, teacher_load=teacher_load, school_days=school_days)

@app.route('/student')
@login_required
def student_dashboard():
    if current_user.role != 'student': return redirect(url_for('index'))
    section = None
    if getattr(current_user, 'related_id', None):
        section = Section.query.get(current_user.related_id)
        
    shift_info = "Whole Day"
    
    if section:
        active_run, active_run_actual, is_published = get_visible_schedule_run_for_department(section.department, include_raw=True)
    else:
        active_run, active_run_actual, is_published = None, None, False
        
    grid_data = {}
        
    if section and active_run:
        grid_data = get_schedule_grid_data(section.id, 'section')
        if grid_data: grid_data = compress_grid_for_export(grid_data)
        
        # Dynamically attach shift for template rendering
        settings_dict = {s.key: s.value for s in Setting.query.all()}
        section.shift = get_section_shift(section.department, section.grade_level, settings_dict)
            
    if active_run_actual:
        if is_published:
            last_setup_time = active_run_actual.created_at.strftime('%B %d, %Y %I:%M %p')
        else:
            last_setup_time = "Schedule not yet published"
    else:
        last_setup_time = "Not yet generated"
    return render_template('student_dashboard.html', section=section, grid_data=grid_data, last_setup_time=last_setup_time)

@app.route('/export_image/<view_type>/<int:id>')
def export_image(view_type, id):
    return _export_document(view_type, id, export_mode='image')

@app.route('/export_pdf/<view_type>/<int:id>')
def export_pdf(view_type, id):
    return _export_document(view_type, id, export_mode='pdf')

def get_sch_shift(sch, settings_dict):
    if sch.section:
        return get_section_shift(sch.section.department, sch.section.grade_level, settings_dict)
    elif getattr(sch, 'batch', None):
        return get_section_shift('JHS', sch.batch.grade_level, settings_dict)
    return 'AM'

def get_classroom_shift_grids(classroom, schedules, settings_dict, is_condensed=True, default_force_start=None, default_force_end=None, mock_context=None):
    room_schedules = [s for s in schedules if s.room_id is not None and int(s.room_id) == int(classroom.id)]
    
    if classroom.building != 'JHS':
        if is_condensed:
            return [{'grid': prepare_condensed_grid(classroom.id, 'classroom', room_schedules, force_start=default_force_start, force_end=default_force_end, mock_context=mock_context), 'shift': ''}]
        else:
            return [{'grid': prepare_schedule_grid(classroom.id, 'classroom', room_schedules, force_start=default_force_start, force_end=default_force_end, mock_context=mock_context), 'shift': ''}]
            
    am_schedules = []
    pm_schedules = []
    for sch in room_schedules:
        if get_sch_shift(sch, settings_dict) == 'PM':
            pm_schedules.append(sch)
        else:
            am_schedules.append(sch)
            
    grids = []
    if am_schedules and pm_schedules:
        am_start = settings_dict.get('jhs_am_start', '06:00')
        am_end = settings_dict.get('jhs_am_end', '12:00')
        pm_start = settings_dict.get('jhs_pm_start', '12:00')
        pm_end = settings_dict.get('jhs_pm_end', '18:00')
        if is_condensed:
            grids.append({'grid': prepare_condensed_grid(classroom.id, 'classroom', am_schedules, force_start=am_start, force_end=am_end), 'shift': 'AM Shift'})
            grids.append({'grid': prepare_condensed_grid(classroom.id, 'classroom', pm_schedules, force_start=pm_start, force_end=pm_end), 'shift': 'PM Shift'})
        else:
            grids.append({'grid': prepare_schedule_grid(classroom.id, 'classroom', am_schedules, force_start=am_start, force_end=am_end, mock_context=mock_context), 'shift': 'AM Shift'})
            grids.append({'grid': prepare_schedule_grid(classroom.id, 'classroom', pm_schedules, force_start=pm_start, force_end=pm_end, mock_context=mock_context), 'shift': 'PM Shift'})
    else:
        if is_condensed:
            grids.append({'grid': prepare_condensed_grid(classroom.id, 'classroom', room_schedules, force_start=default_force_start, force_end=default_force_end, mock_context=mock_context), 'shift': ''})
        else:
            grids.append({'grid': prepare_schedule_grid(classroom.id, 'classroom', room_schedules, force_start=default_force_start, force_end=default_force_end, mock_context=mock_context), 'shift': ''})
            
    return grids

def _export_document(view_type, id, export_mode):
    active_runs = get_visible_schedule_runs()
    schedules = []
    run_filter = [r.id for r in active_runs] if active_runs else [-1]
    if view_type == 'teacher':
        entity = Teacher.query.get_or_404(id)
    elif view_type == 'section':
        entity = Section.query.get_or_404(id)
        settings_dict = {s.key: s.value for s in Setting.query.all()}
        entity.shift = get_section_shift(entity.department, entity.grade_level, settings_dict)
    elif view_type == 'classroom':
        entity = Classroom.query.get_or_404(id)
    else:
        return "Invalid type", 400
        
    if current_user.is_authenticated and current_user.role in ['admin_jhs', 'admin_shs']:
        if hasattr(entity, 'department') and getattr(entity, 'department') not in [current_user_department(), 'Both']:
            abort(403)
        if hasattr(entity, 'building') and not can_access_department(getattr(entity, 'building')):
            abort(403)
        
    schedules = get_entity_schedules(id, view_type, run_filter)
        
    if view_type == 'classroom':
        settings_dict = {s.key: s.value for s in Setting.query.all()}
        grids_data = get_classroom_shift_grids(entity, schedules, settings_dict, is_condensed=True)
    else:
        grids_data = [{'grid': prepare_condensed_grid(id, view_type, schedules), 'shift': ''}]

    template = 'export_schedule.html'

    active_run, active_run_actual, is_published = get_visible_schedule_run(include_raw=True)
    if active_run_actual:
        if is_published:
            last_setup_time = active_run_actual.created_at.strftime('%B %d, %Y %I:%M %p')
        else:
            last_setup_time = "Schedule not yet published"
    else:
        last_setup_time = "Not yet generated"
    school_name = Setting.query.filter_by(key='school_name').first()
    school_name = school_name.value if school_name else "Andres M. Luciano High School"
    school_year = Setting.query.filter_by(key='school_year').first()
    school_year = school_year.value if school_year else "2023-2024"

    _, base_filename = get_export_filename(False, view_type, entity, 'PDF')
    return render_template(template, entity=entity, grids_data=grids_data, 
                           view_type=view_type, last_setup_time=last_setup_time,
                           school_name=school_name, school_year=school_year, export_mode=export_mode,
                           download_filename=base_filename)

@app.route('/schedule')
def public_schedule():
    sections = Section.query.all()
    sections.sort(key=lambda x: (str(x.department or ""), natural_sort_key(str(x.grade_level)), natural_sort_key(x.name)))
    classrooms = Classroom.query.all()
    classrooms.sort(key=lambda x: natural_sort_key(x.name))
    
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    for sec in sections:
        sec.shift = get_section_shift(sec.department, sec.grade_level, settings_dict)
    
    selected_sec_id = request.args.get('section_id')
    selected_class_id = request.args.get('classroom_id')
    
    run_id_param = request.args.get('run_id')
    is_embedded = request.args.get('embedded') == '1'
    if run_id_param:
        active_run = ScheduleRun.query.get(run_id_param)
        run_id_val = int(run_id_param)
    else:
        active_run = get_visible_schedule_run()
        run_id_val = None
    
    section = None
    classroom = None
    grid_data = None
    
    if selected_sec_id:
        try:
            section = Section.query.get(int(selected_sec_id))
        except (ValueError, TypeError):
            flash("Invalid section selected.", "error")
            return redirect(url_for('public_schedule'))
            
        if section and active_run:
            grid_data = get_schedule_grid_data(section.id, 'section', run_id=run_id_val)
            if grid_data: grid_data = compress_grid_for_export(grid_data)
            section.shift = get_section_shift(section.department, section.grade_level, settings_dict)
            
    elif selected_class_id:
        try:
            classroom = Classroom.query.get(int(selected_class_id))
        except (ValueError, TypeError):
            flash("Invalid classroom selected.", "error")
            return redirect(url_for('public_schedule'))
            
        if classroom and active_run:
            schedules = get_entity_schedules(classroom.id, 'classroom', run_id=run_id_val)
            grid_data = prepare_condensed_grid(classroom.id, 'classroom', schedules)
            if grid_data and classroom.building == 'JHS':
                am_secs = set()
                pm_secs = set()
                for sch in schedules:
                    if sch.section:
                        if get_sch_shift(sch, settings_dict) == 'PM':
                            pm_secs.add(sch.section)
                        else:
                            am_secs.add(sch.section)
                grid_data['am_sections'] = sorted(list(am_secs), key=lambda x: x.name)
                grid_data['pm_sections'] = sorted(list(pm_secs), key=lambda x: x.name)
            
    return render_template('public_schedule.html', sections=sections, section=section, classrooms=classrooms, classroom=classroom, grid_data=grid_data, active_run=active_run, is_embedded=is_embedded, run_id=run_id_val)

import re

def sort_export_entities(entities, view_type):
    if not entities:
        return entities
        
    def natural_sort_key(s):
        return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s))]

    if view_type == 'section':
        jhs = []
        shs = []
        other = []
        for e in entities:
            if e.department == 'JHS':
                jhs.append(e)
            elif e.department == 'SHS':
                shs.append(e)
            else:
                other.append(e)
                
        def sec_sort_key(e):
            try:
                g = int(re.search(r'\d+', str(e.grade_level)).group())
            except:
                g = 999
            return (g, natural_sort_key(e.name))
            
        return sorted(jhs, key=sec_sort_key) + sorted(shs, key=sec_sort_key) + sorted(other, key=sec_sort_key)
        
    elif view_type == 'teacher':
        jhs = []
        shs = []
        other = []
        for e in entities:
            if e.department == 'JHS':
                jhs.append(e)
            elif e.department == 'SHS':
                shs.append(e)
            else:
                other.append(e)
                
        return sorted(jhs, key=lambda x: natural_sort_key(x.name)) + sorted(shs, key=lambda x: natural_sort_key(x.name)) + sorted(other, key=lambda x: natural_sort_key(x.name))
        
    elif view_type == 'classroom':
        jhs = []
        shs = []
        other = []
        for e in entities:
            # Map building to conceptual department grouping
            if getattr(e, 'building', None) == 'JHS':
                jhs.append(e)
            elif getattr(e, 'building', None) == 'SHS':
                shs.append(e)
            else:
                other.append(e)
                
        return sorted(jhs, key=lambda x: natural_sort_key(x.name)) + sorted(shs, key=lambda x: natural_sort_key(x.name)) + sorted(other, key=lambda x: natural_sort_key(x.name))
        
    return entities

@app.route('/export_pdf_bulk/<view_type>/<filter_value>', strict_slashes=False)
@login_required
def export_pdf_bulk(view_type, filter_value):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs', 'teacher']:
        abort(403)
        
    if current_user.role in ['admin_jhs', 'admin_shs']:
        if filter_value not in [current_user_department(), 'Both', 'Active']:
            abort(403)
        
    active_runs = get_visible_schedule_runs()
    run_filter = [r.id for r in active_runs] if active_runs else [-1]
    schedules = get_all_active_schedules(run_filter)
    
    entities = []
    if view_type == 'section':
        if filter_value in ['JHS', 'SHS']: entities = Section.query.filter_by(department=filter_value).all()
        else: entities = Section.query.all()
    elif view_type == 'teacher':
        if filter_value == 'All':
            entities = Teacher.query.filter(Teacher.name != 'TBA').order_by(Teacher.name).all()
        else:
            active_ids = {sch.teacher_id for sch in schedules if sch.teacher_id is not None and (sch.section_id is not None or sch.batch_id is not None or sch.room_id is not None)}
            entities = [t for t in Teacher.query.filter(Teacher.id.in_(active_ids)).all() if t.name.lower() != 'tba']
    elif view_type == 'classroom':
        if filter_value == 'All':
            entities = Classroom.query.all()
        else:
            active_ids = {sch.room_id for sch in schedules if sch.room_id is not None and (sch.section_id is not None or sch.batch_id is not None or sch.room_id is not None)}
            entities = Classroom.query.filter(Classroom.id.in_(active_ids)).all()

    if not active_runs or not entities:
        flash("No active schedule or matching entities found.", "error")
        return redirect(url_for('admin_setup'))

    entities = sort_export_entities(entities, view_type)

    # Prepare all grids and attach metadata
    # NOTE: No global forcing here as per user request for condensed individual exports
    bulk_data = []
    for entity in entities:
        is_shs = True # Force condensed format for all bulk exports
        ent_sch = get_entity_schedules(entity.id, view_type, run_filter)
        
        if view_type == 'teacher':
            bulk_data.append({'entity': entity, 'grid_data': prepare_condensed_grid(entity.id, view_type, ent_sch), 'is_condensed': True})
        elif view_type == 'section':
            settings_dict = {s.key: s.value for s in Setting.query.all()}
            entity.shift = get_section_shift(entity.department, entity.grade_level, settings_dict)
            bulk_data.append({'entity': entity, 'grid_data': prepare_condensed_grid(entity.id, view_type, ent_sch), 'is_condensed': True})
        elif view_type == 'classroom':
            settings_dict = {s.key: s.value for s in Setting.query.all()}
            cls_grids = get_classroom_shift_grids(entity, ent_sch, settings_dict, is_condensed=True)
            for g in cls_grids:
                bulk_data.append({'entity': entity, 'grid_data': g['grid'], 'is_condensed': True, 'shift_label': g['shift']})
        else:
            bulk_data.append({'entity': entity, 'grid_data': prepare_condensed_grid(entity.id, view_type, ent_sch), 'is_condensed': True})

    school_name = Setting.query.filter_by(key='school_name').first()
    school_name = school_name.value if school_name else "Andres M. Luciano High School"
    school_year = Setting.query.filter_by(key='school_year').first()
    school_year = school_year.value if school_year else "2023-2024"
    last_setup_time = max(r.created_at for r in active_runs).strftime('%B %d, %Y %I:%M %p')

    _, base_filename = get_export_filename(True, view_type, filter_value, 'PDF')
    return render_template('export_schedule.html', 
                           grids_data=bulk_data, view_type=view_type,
                           school_name=school_name, school_year=school_year,
                           last_setup_time=last_setup_time, download_filename=base_filename)

def write_schedule_to_excel(writer, entity, view_type, schedules):
    grids_to_write = []
    
    if view_type == 'classroom':
        settings_dict = {s.key: s.value for s in Setting.query.all()}
        cls_grids = get_classroom_shift_grids(entity, schedules, settings_dict, is_condensed=True)
        for g in cls_grids:
            sheet_name = f"{entity.name[:21]} {g['shift']}".strip() if g['shift'] else entity.name[:31]
            grids_to_write.append((g['grid'], sheet_name, g['shift']))
    else:
        grids_to_write.append((prepare_condensed_grid(entity.id, view_type, schedules), entity.name[:31], ''))

    for grid_data, sheet_name, shift_label in grids_to_write:
        days = grid_data['days']
        slots = grid_data['time_slots']
        occupied = grid_data['occupied']
        spans = grid_data['spans']
        grid = grid_data['grid']

        safe_sheet_name = sheet_name.replace('/', '-').replace('\\', '-').replace('?', '').replace('*', '').replace('[', '').replace(']', '')
        if not safe_sheet_name: safe_sheet_name = "Sheet"
        
        worksheet = writer.book.add_worksheet(safe_sheet_name)
        worksheet.hide_gridlines(2)

        header_title_format = writer.book.add_format({
            'bold': True, 'align': 'center', 'valign': 'vcenter'
        })
        
        num_cols = len(days)
        school_name_setting = Setting.query.filter_by(key='school_name').first()
        school_name = school_name_setting.value if school_name_setting else "Andres M. Luciano High School"
        school_year_setting = Setting.query.filter_by(key='school_year').first()
        school_year = school_year_setting.value if school_year_setting else "2023-2024"
        
        # Row 0: School Name and Year
        worksheet.merge_range(0, 0, 0, num_cols, f"{school_name} {school_year}", header_title_format)

        # Row 1: Entity Title
        if view_type == 'section':
            title_text = f"Grade {entity.grade_level} - {entity.name}"
        else:
            title_text = entity.name
            
        if shift_label:
            title_text += f" – {shift_label}"
            
        worksheet.merge_range(1, 0, 1, num_cols, title_text, header_title_format)

        # Row 2: Entity Details
        if view_type == 'section':
            adviser_name = entity.adviser.name if entity.adviser else '--'
            details_text = f"Adviser: {adviser_name}    Homeroom: {entity.name}"
            if entity.track:
                details_text += f"    Track: {entity.track.name}"
        elif view_type == 'teacher':
            details_text = f"Department: {entity.department}"
        elif view_type == 'classroom':
            details_text = f"Building: {entity.building}"
        else:
            details_text = ""
            
        worksheet.merge_range(2, 0, 2, num_cols, details_text, header_title_format)

        header_format = writer.book.add_format({
            'bold': True, 'align': 'center', 'valign': 'vcenter', 'border': 1, 'bg_color': '#D3D3D3', 'text_wrap': True
        })
        cell_format = writer.book.add_format({
            'align': 'center', 'valign': 'vcenter', 'border': 1, 'text_wrap': True
        })
        format_cache = {}
        time_format = writer.book.add_format({
            'bold': True, 'align': 'center', 'valign': 'vcenter', 'border': 1, 'bg_color': '#F0F0F0'
        })
        break_format = writer.book.add_format({
            'bold': True, 'align': 'center', 'valign': 'vcenter', 'border': 1, 'bg_color': '#FFFFE0'
        })

        start_row = 4
        worksheet.write(start_row, 0, "Time Interval", header_format)
        for c, day in enumerate(days, 1):
            worksheet.write(start_row, c, day, header_format)

        for r, slot in enumerate(slots, 1):
            curr_row = start_row + r
            worksheet.set_row(curr_row, 40) # Enforce fixed row height for uniform spacing
            worksheet.write(curr_row, 0, f"{slot} - {grid_data['slot_ranges'][slot]}", time_format)
            for c, day in enumerate(days, 1):
                if not occupied[slot][day]:
                    sch = grid[slot][day]
                    if isinstance(sch, str):
                        span = spans[slot][day]
                        end_slot_idx = slots.index(slot) + span - 1
                        end_time = grid_data['slot_ranges'][slots[end_slot_idx]]
                        cell_text = f"{sch}\n{slot} - {end_time}"
                        if span > 1:
                            worksheet.merge_range(curr_row, c, curr_row + span - 1, c, cell_text, break_format)
                        else:
                            worksheet.write(curr_row, c, cell_text, break_format)
                    elif sch:
                        cell_items = grid_data.get('multi_grid', {}).get(slot, {}).get(day, [])
                        if not cell_items:
                            cell_items = [{'type': 'schedule', 'value': sch}]
                            
                        all_text_lines = []
                        for item in cell_items:
                            if item['type'] == 'schedule':
                                text_lines = format_schedule_cell(item['value'], view_type)
                                all_text_lines.append("\n".join(text_lines))
                                
                        cell_text = "\n\n".join(all_text_lines)
                        span = spans[slot][day]
                        
                        main_sch = cell_items[0]['value'] if cell_items and cell_items[0]['type'] == 'schedule' else sch
                        
                        if view_type == 'teacher':
                            color_hex = get_section_color(main_sch.section) or '#FFFFFF'
                        else:
                            color_hex = get_subject_color(main_sch.subject) or '#FFFFFF'
                            
                        if color_hex not in format_cache:
                            format_cache[color_hex] = writer.book.add_format({
                                'align': 'center', 'valign': 'vcenter', 'border': 1, 'text_wrap': True, 'bg_color': color_hex
                            })
                        subj_format = format_cache[color_hex]
                        
                        if span > 1:
                            worksheet.merge_range(curr_row, c, curr_row + span - 1, c, cell_text, subj_format)
                        else:
                            worksheet.write(curr_row, c, cell_text, subj_format)
                    else:
                        worksheet.write(curr_row, c, "", cell_format)

        worksheet.set_column('A:A', 18)
        for col_idx in range(1, len(days) + 1):
            col_letter = chr(65 + col_idx)
            worksheet.set_column(f'{col_letter}:{col_letter}', 25)

def write_schedule_to_word(doc, entity, view_type, schedules, school_name, school_year):
    grids_to_write = []
    
    if view_type == 'classroom':
        settings_dict = {s.key: s.value for s in Setting.query.all()}
        cls_grids = get_classroom_shift_grids(entity, schedules, settings_dict, is_condensed=True)
        for g in cls_grids:
            grids_to_write.append((g['grid'], g['shift']))
    else:
        grids_to_write.append((prepare_condensed_grid(entity.id, view_type, schedules), ""))

    for i, (grid_data, shift_label) in enumerate(grids_to_write):
        if i > 0:
            doc.add_page_break()

        days = grid_data['days']
        slots = grid_data['time_slots']

        # Header Line 1: School Name and Year
        header = doc.add_heading(f"{school_name} {school_year}", 0)
        header.alignment = WD_ALIGN_PARAGRAPH.CENTER
        header.paragraph_format.space_before = Pt(0)
        header.paragraph_format.space_after = Pt(0)
        
        # Header Line 2: Entity Title
        if view_type == 'section':
            title_text = f"Grade {entity.grade_level} - {entity.name}"
        else:
            title_text = entity.name
            
        if shift_label:
            title_text += f" – {shift_label}"

        title = doc.add_heading(title_text, level=1)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title.paragraph_format.space_before = Pt(0)
        title.paragraph_format.space_after = Pt(4)
        
        # Header Line 3: Entity Details
        if view_type == 'section':
            adviser_name = entity.adviser.name if entity.adviser else '--'
            details_text = f"Adviser: {adviser_name}    Homeroom: {entity.name}"
            if entity.track:
                details_text += f"    Track: {entity.track.name}"
        elif view_type == 'teacher':
            details_text = f"Department: {entity.department}"
        elif view_type == 'classroom':
            details_text = f"Building: {entity.building}"
        else:
            details_text = ""
            
        if details_text:
            details_p = doc.add_paragraph()
            details_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            details_p.paragraph_format.space_before = Pt(0)
            details_p.paragraph_format.space_after = Pt(6)
            details_run = details_p.add_run(details_text)
            details_run.bold = True
            
        # Create Table
        table = doc.add_table(rows=len(slots) + 1, cols=len(days) + 1)
        table.style = 'Table Grid'
        table.autofit = False
        
        col_width = Mm(277) / (len(days) + 1)
        for i, row in enumerate(table.rows):
            if i > 0:
                row.height = Pt(38)
                row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
            for cell in row.cells:
                cell.width = col_width
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        
        # Header Row
        hdr_cells = table.rows[0].cells
        hdr_cells[0].text = 'Time'
        for j, day in enumerate(days):
            hdr_cells[j+1].text = day
            
        # Styling headers
        def set_cell_background(cell, fill_color):
            shading_elm = OxmlElement('w:shd')
            shading_elm.set(qn('w:fill'), fill_color)
            cell._tc.get_or_add_tcPr().append(shading_elm)

        for cell in hdr_cells:
            set_cell_background(cell, "1F4E78")
            if cell.paragraphs and cell.paragraphs[0].runs:
                run = cell.paragraphs[0].runs[0]
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                run.font.size = Pt(9)
                run.bold = True
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            cell.paragraphs[0].paragraph_format.space_before = Pt(0)
            cell.paragraphs[0].paragraph_format.space_after = Pt(0)

        # Fill Data
        for s_idx, slot in enumerate(slots):
            row_cells = table.rows[s_idx+1].cells
            row_cells[0].text = f"{slot} – {grid_data['slot_ranges'][slot]}"
            row_cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            row_cells[0].paragraphs[0].paragraph_format.space_before = Pt(0)
            row_cells[0].paragraphs[0].paragraph_format.space_after = Pt(0)
            if row_cells[0].paragraphs[0].runs:
                row_cells[0].paragraphs[0].runs[0].font.size = Pt(8)
            for d_idx, day in enumerate(days):
                if not grid_data['occupied'][slot][day]:
                    cell = row_cells[d_idx+1]
                    sch = grid_data['grid'][slot][day]
                    span = grid_data['spans'][slot][day]
                    
                    if isinstance(sch, str):
                        span = grid_data['spans'][slot][day]
                        end_slot_idx = slots.index(slot) + span - 1
                        end_time = grid_data['slot_ranges'][slots[end_slot_idx]]
                        cell.text = f"{sch}\n{slot} - {end_time}"
                        set_cell_background(cell, "F1F5FA")
                    elif sch:
                        cell_items = grid_data.get('multi_grid', {}).get(slot, {}).get(day, [])
                        if not cell_items:
                            cell_items = [{'type': 'schedule', 'value': sch}]
                            
                        all_text_lines = []
                        for item in cell_items:
                            if item['type'] == 'schedule':
                                text_lines = format_schedule_cell(item['value'], view_type)
                                all_text_lines.append("\n".join(text_lines))
                                
                        cell.text = "\n\n".join(all_text_lines)
                        
                        main_sch = cell_items[0]['value'] if cell_items and cell_items[0]['type'] == 'schedule' else sch
                        
                        if view_type == 'teacher':
                            color_hex = get_section_color(main_sch.section).replace('#', '')
                        else:
                            color_hex = get_subject_color(main_sch.subject).replace('#', '')
                            
                        set_cell_background(cell, color_hex)
                    
                    # Internal Alignment
                    for paragraph in cell.paragraphs:
                        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        paragraph.paragraph_format.space_before = Pt(0)
                        paragraph.paragraph_format.space_after = Pt(0)
                        for run in paragraph.runs:
                            run.font.size = Pt(8)

                    if span > 1:
                        # In python-docx, we merge cells manually
                        for k in range(1, span):
                            if (s_idx + 1 + k) < len(table.rows):
                                cell.merge(table.rows[s_idx+1+k].cells[d_idx+1])

@app.route('/export_word/<view_type>/<int:id>')
@login_required
def export_word(view_type, id):
    if current_user.role not in ['admin', 'teacher']:
        flash("Export to this format is restricted to staff only.", "error")
        return redirect(url_for('index'))
    active_run = get_visible_schedule_run()
    schedules = []
    run_filter = active_run.id if active_run else -1
    if view_type == 'teacher':
        entity = Teacher.query.get_or_404(id)
        schedules = get_entity_schedules(id, view_type, run_filter)
    elif view_type == 'section':
        entity = Section.query.get_or_404(id)
        schedules = get_entity_schedules(id, view_type, run_filter)
    elif view_type == 'classroom':
        entity = Classroom.query.get_or_404(id)
        schedules = get_entity_schedules(id, view_type, run_filter)
    else:
        return "Invalid type", 400
        
    school_name = Setting.query.filter_by(key='school_name').first()
    school_name = school_name.value if school_name else "Andres M. Luciano High School"
    school_year = Setting.query.filter_by(key='school_year').first()
    school_year = school_year.value if school_year else "2023-2024"

    doc = docx.Document()
    for section in doc.sections:
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width = Mm(297)
        section.page_height = Mm(210)
        section.top_margin = Mm(10)
        section.bottom_margin = Mm(10)
        section.left_margin = Mm(10)
        section.right_margin = Mm(10)
        # XML-level override to guarantee landscape in Word
        sectPr = section._sectPr
        pgSz = sectPr.find(qn('w:pgSz'))
        if pgSz is not None:
            pgSz.set(qn('w:orient'), 'landscape')
            pgSz.set(qn('w:w'), '16838')
            pgSz.set(qn('w:h'), '11906')
    write_schedule_to_word(doc, entity, view_type, schedules, school_name, school_year)
    
    output = io.BytesIO()
    doc.save(output)
    output.seek(0)
    filename, _ = get_export_filename(False, view_type, entity, 'DOC')
    try:
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"DOWNLOAD_FILE: {filename}",
            module="Export"
        )
    except Exception as e:
        app.logger.error(f"Failed to log export download: {str(e)}")
    return send_file(output, as_attachment=True, download_name=filename)

@app.route('/export_word_bulk/<view_type>/<filter_value>', strict_slashes=False)
@login_required
def export_word_bulk(view_type, filter_value):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs', 'teacher']:
        abort(403)
        
    if current_user.role in ['admin_jhs', 'admin_shs']:
        if filter_value not in [current_user_department(), 'Both', 'Active']:
            abort(403)
    
    active_runs = get_visible_schedule_runs()
    run_filter = [r.id for r in active_runs] if active_runs else [-1]
    schedules = get_all_active_schedules(run_filter)
    
    entities = []
    if view_type == 'section':
        if filter_value == 'All': entities = Section.query.all()
        else: entities = Section.query.filter_by(department=filter_value).all()
    elif view_type == 'teacher':
        if filter_value == 'All':
            entities = [t for t in Teacher.query.all() if t.name.lower() != 'tba']
        else:
            active_ids = {sch.teacher_id for sch in schedules if sch.teacher_id is not None and (sch.section_id is not None or sch.batch_id is not None or sch.room_id is not None)}
            entities = [t for t in Teacher.query.filter(Teacher.id.in_(active_ids)).all() if t.name.lower() != 'tba']
    elif view_type == 'classroom':
        if filter_value == 'All':
            entities = Classroom.query.all()
        else:
            active_ids = {sch.room_id for sch in schedules if sch.room_id is not None and (sch.section_id is not None or sch.batch_id is not None or sch.room_id is not None)}
            entities = Classroom.query.filter(Classroom.id.in_(active_ids)).all()
            
    if not active_runs:
        flash("No active schedule found. Please generate or restore a schedule first.", "error")
        return redirect(url_for('admin_setup'))

    if not schedules:
        flash("The active schedule run contains no assignments.", "error")
        return redirect(url_for('admin_setup'))

    if not entities:
        flash("No entities found for the selected filter.", "error")
        return redirect(url_for('admin_setup'))
        
    entities = sort_export_entities(entities, view_type)
        
    school_name = Setting.query.filter_by(key='school_name').first()
    school_name = school_name.value if school_name else "Andres M. Luciano High School"
    school_year = Setting.query.filter_by(key='school_year').first()
    school_year = school_year.value if school_year else "2023-2024"

    doc = docx.Document()
    for section in doc.sections:
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width = Mm(297)
        section.page_height = Mm(210)
        section.top_margin = Mm(10)
        section.bottom_margin = Mm(10)
        section.left_margin = Mm(10)
        section.right_margin = Mm(10)
        # XML-level override to guarantee landscape in Word
        sectPr = section._sectPr
        pgSz = sectPr.find(qn('w:pgSz'))
        if pgSz is not None:
            pgSz.set(qn('w:orient'), 'landscape')
            pgSz.set(qn('w:w'), '16838')
            pgSz.set(qn('w:h'), '11906')
    for i, entity in enumerate(entities):
        ent_sch = get_entity_schedules(entity.id, view_type, run_filter)
        write_schedule_to_word(doc, entity, view_type, ent_sch, school_name, school_year)
        if i < len(entities) - 1:
            doc.add_page_break()
            
    output = io.BytesIO()
    doc.save(output)
    output.seek(0)
    filename, _ = get_export_filename(True, view_type, filter_value, 'DOC')
    try:
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"DOWNLOAD_FILE: {filename}",
            module="Export"
        )
    except Exception as e:
        app.logger.error(f"Failed to log export download: {str(e)}")
    return send_file(output, as_attachment=True, download_name=filename)

@app.route('/export_excel/<view_type>/<int:id>')
@login_required
def export_excel(view_type, id):
    if current_user.role not in ['admin', 'teacher']:
        flash("Export to this format is restricted to staff only.", "error")
        return redirect(url_for('index'))
    active_run = get_visible_schedule_run()
    schedules = []
    run_filter = active_run.id if active_run else -1
    if view_type == 'teacher':
        entity = Teacher.query.get_or_404(id)
        schedules = get_entity_schedules(id, view_type, run_filter)
    elif view_type == 'section':
        entity = Section.query.get_or_404(id)
        schedules = get_entity_schedules(id, view_type, run_filter)
    elif view_type == 'classroom':
        entity = Classroom.query.get_or_404(id)
        schedules = get_entity_schedules(id, view_type, run_filter)
    else:
        return "Invalid type", 400
        
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        write_schedule_to_excel(writer, entity, view_type, schedules)
    output.seek(0)
    filename, _ = get_export_filename(False, view_type, entity, 'XLSX')
    try:
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"DOWNLOAD_FILE: {filename}",
            module="Export"
        )
    except Exception as e:
        app.logger.error(f"Failed to log export download: {str(e)}")
    return send_file(output, as_attachment=True, download_name=filename)

@app.route('/export_excel_bulk/<view_type>/<filter_value>', strict_slashes=False)
@login_required
def export_excel_bulk(view_type, filter_value):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs', 'teacher']:
        abort(403)
        
    if current_user.role in ['admin_jhs', 'admin_shs']:
        if filter_value not in [current_user_department(), 'Both', 'Active']:
            abort(403)
    
    active_runs = get_visible_schedule_runs()
    run_filter = [r.id for r in active_runs] if active_runs else [-1]
    schedules = get_all_active_schedules(run_filter)
    
    entities = []
    if view_type == 'section':
        if filter_value == 'All':
            entities = Section.query.all()
        else:
            entities = Section.query.filter_by(department=filter_value).all()
    elif view_type == 'teacher':
        if filter_value == 'All':
            entities = Teacher.query.filter(Teacher.name != 'TBA').order_by(Teacher.name).all()
        else:
            active_ids = {sch.teacher_id for sch in schedules if sch.teacher_id is not None and (sch.section_id is not None or sch.batch_id is not None or sch.room_id is not None)}
            entities = [t for t in Teacher.query.filter(Teacher.id.in_(active_ids)).all() if t.name.lower() != 'tba']
    elif view_type == 'classroom':
        if filter_value == 'All':
            entities = Classroom.query.all()
        else:
            active_ids = {sch.room_id for sch in schedules if sch.room_id is not None and (sch.section_id is not None or sch.batch_id is not None or sch.room_id is not None)}
            entities = Classroom.query.filter(Classroom.id.in_(active_ids)).all()
            
    if not active_runs:
        flash("No active schedule found. Please generate or restore a schedule first.", "error")
        return redirect(url_for('admin_setup'))

    if not schedules:
        flash("The active schedule run contains no assignments.", "error")
        return redirect(url_for('admin_setup'))

    if not entities:
        flash("No entities found for the selected filter.", "error")
        return redirect(url_for('admin_setup'))
        
    entities = sort_export_entities(entities, view_type)
        
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        for entity in entities:
            # Sheet names must be unique. If names collide, add ID.
            ent_sch = get_entity_schedules(entity.id, view_type, run_filter)
            write_schedule_to_excel(writer, entity, view_type, ent_sch)
    output.seek(0)
    
    filename, _ = get_export_filename(True, view_type, filter_value, 'XLSX')
    try:
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"DOWNLOAD_FILE: {filename}",
            module="Export"
        )
    except Exception as e:
        app.logger.error(f"Failed to log export download: {str(e)}")
    return send_file(output, as_attachment=True, download_name=filename)

@app.route('/admin/user/toggle_status/<int:id>', methods=['POST'])
@login_required
def admin_toggle_user_status(id):
    if not current_user.is_super_admin and current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return jsonify({'error': 'Unauthorized'}), 403
        
    user_to_toggle = User.query.get_or_404(id)
    
    if user_to_toggle.username == 'super':
        return jsonify({'error': 'The permanent super admin account cannot be deactivated.'}), 403
        
    # Prevent disabling oneself or super admins
    if user_to_toggle.id == current_user.id:
        return jsonify({'error': 'Cannot disable your own account'}), 400
    if user_to_toggle.is_super_admin and not current_user.is_super_admin:
        return jsonify({'error': 'Unauthorized to modify super admin accounts'}), 403
        
    user_to_toggle.is_active = not user_to_toggle.is_active
    
    # Sync associated Teacher scheduling status if applicable
    if user_to_toggle.role == 'teacher' and user_to_toggle.related_id:
        teacher = Teacher.query.get(user_to_toggle.related_id)
        if teacher:
            teacher.is_active = user_to_toggle.is_active
            
    db.session.commit()
    
    action_type = "Enabled" if user_to_toggle.is_active else "Disabled"
    log_activity(
        current_user.username, 
        current_user.role, 
        f"{action_type} account access for user: {user_to_toggle.username}", 
        "Access Management"
    )
    
    return jsonify({
        'success': True, 
        'is_active': user_to_toggle.is_active, 
        'msg': f"Account {action_type.lower()} successfully."
    })

 # Initialize DB command
@app.cli.command('initdb')
def initdb_command():
    """Creates the database tables and admin user."""
    db.create_all()
    # Create default admin user
    if not User.query.filter_by(username='admin').first():
        admin = User(
            username='admin',
            password=generate_password_hash('admin123'),
            role='admin'
        )
        db.session.add(admin)
        db.session.commit()
    print('Initialized the database.')

@app.route('/admin/import/template/<module>')
@login_required
def download_import_template(module):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return redirect(url_for('index'))
        
    templates = {
        'teachers': {
            'headers': ['Name', 'Department', 'Is Master', 'Max Teaching Load (minutes)', 'Stay Window (minutes)', 'Prioritize Section A', 'Preferred Days', 'Subjects', 'Grade Levels', 'Assignment Targets'],
            'rows': [
                ['--- INSTRUCTIONS ---', 'JHS | SHS | Both', 'Yes | No', 'Number (e.g. 360)', 'Number (e.g. 540)', 'Yes | No', 'E.g. Mon-Fri, M,W,F', 'Comma separated (e.g. Math, Science)', 'Comma separated (e.g. 7,8)', 'Subject:Count (e.g. Math:2, Science:1)'],
                ['Sample Teacher', 'JHS', 'No', '360', '540', 'No', 'Mon-Fri', 'Math, Science', '7,8', 'Math:2, Science:1']
            ]
        },
        'classrooms': {
            'headers': ['Room Name', 'Building', 'Type'],
            'rows': [
                ['--- INSTRUCTIONS ---', 'JHS | SHS | Both', 'Room | Laboratory'],
                ['Sample Room', 'Both', 'Room']
            ]
        },
        'sections': {
            'headers': ['Section Name', 'Department', 'Grade Level', 'Track', 'Adviser', 'Room', 'Is Section A'],
            'rows': [
                ['--- INSTRUCTIONS ---', 'JHS | SHS', '7 to 12', 'STEM | HUMSS | ABM | GAS | TVL-ICT', 'Exact Teacher Name', 'Exact Room Name', 'Yes | No'],
                ['Sample Section', 'JHS', '7', '', 'Sample Teacher', 'Sample Room', 'No']
            ]
        },
        'subjects': {
            'headers': ['Subject Name', 'Department', 'Duration', 'Requires Lab', 'TLE Specialization', 'Meetings Per Week', 'Grade Level', 'Track'],
            'rows': [
                ['--- INSTRUCTIONS ---', 'JHS | SHS', 'Number (e.g. 60)', 'Yes | No', 'Yes | No', 'Number (e.g. 4)', '7 to 12', 'STEM | HUMSS'],
                ['Sample Subject', 'JHS', '60', 'No', 'No', '4', '7', '']
            ]
        }
    }
    
    if module not in templates:
        flash('Invalid template requested.', 'error')
        return redirect(url_for('admin_dashboard'))
        
    data = templates[module]
            
    df = pd.DataFrame(data['rows'], columns=data['headers'])
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Template')
    
    output.seek(0)
    
    filename = f"{module}_template.xlsx"
    try:
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"DOWNLOAD_EXCEL_TEMPLATE: {filename}",
            module="Import"
        )
    except Exception as e:
        app.logger.error(f"Failed to log template download: {str(e)}")
    
    return send_file(
        output,
        download_name=filename,
        as_attachment=True,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

@app.route('/admin/export/live/<module>')
@login_required
def download_live_data(module):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return redirect(url_for('index'))
        
    from models import Teacher, Classroom, Section, Subject
    
    headers = []
    rows = []
    
    def dept_weight(dept):
        d = str(dept or "").strip().upper()
        if d == 'JHS': return 1
        if d == 'SHS': return 2
        return 3
    
    if module == 'teachers':
        headers = ['Name', 'Department', 'Is Master', 'Max Teaching Load (minutes)', 'Stay Window (minutes)', 'Handle Sec A', 'Preferred Days', 'Subjects', 'Grade Levels', 'Assignment Targets']
        query = filter_queryset_by_department(Teacher.query, Teacher)
        teachers = [t for t in query.all() if t.name.lower() != 'tba']
        teachers.sort(key=lambda x: dept_weight(x.department))
        for t in teachers:
            targets_str = ", ".join([f"{tgt.subject.name}:{tgt.target_sections}" for tgt in getattr(t, 'assignment_targets', [])]) if getattr(t, 'assignment_targets', None) else ""
            rows.append([
                t.name,
                t.department or '',
                'Yes' if getattr(t, 'is_master', False) else 'No',
                t.max_hours_per_day,
                t.stay_window_hours,
                'Yes' if getattr(t, 'handle_sec_a', False) else 'No',
                t.preferred_days or '',
                t.subjects or '',
                t.grade_levels or '',
                targets_str
            ])
            
    elif module == 'classrooms':
        headers = ['Room Name', 'Building', 'Type']
        query = filter_queryset_by_department(Classroom.query, Classroom)
        classrooms = query.all()
        classrooms.sort(key=lambda x: (dept_weight(x.building), str(x.building or ""), natural_sort_key(x.name)))
        for c in classrooms:
            rows.append([
                c.name,
                c.building or '',
                c.room_type or ''
            ])
            
    elif module == 'sections':
        headers = ['Section Name', 'Department', 'Grade Level', 'Track', 'Adviser', 'Room', 'Is Section A']
        query = filter_queryset_by_department(Section.query, Section)
        sections = query.all()
        sections.sort(key=lambda x: (dept_weight(x.department), str(x.department or ""), natural_sort_key(x.grade_level), natural_sort_key(x.name)))
        for s in sections:
            adviser_name = s.adviser.name if s.adviser else ''
            room_name = s.room.name if s.room else ''
            rows.append([
                s.name,
                s.department or '',
                s.grade_level or '',
                s.track.name if getattr(s, 'track', None) else '',
                adviser_name,
                room_name,
                'Yes' if getattr(s, 'is_section_a', False) else 'No'
            ])
            
    elif module == 'subjects':
        headers = ['Subject Name', 'Department', 'Duration', 'Requires Lab', 'TLE Specialization', 'Meetings Per Week', 'Grade Level', 'Track']
        query = filter_queryset_by_department(Subject.query, Subject)
        subjects = query.filter_by(is_system=False).all()
        subjects.sort(key=lambda x: (dept_weight(x.department), natural_sort_key(x.name)))
        for s in subjects:
            rows.append([
                s.name, 
                s.department or '', 
                s.duration_mins, 
                'Yes' if getattr(s, 'requires_lab', False) else 'No',
                'Yes' if getattr(s, 'is_tle_specialization', False) else 'No',
                s.meetings_per_week, 
                s.grade_level or '', 
                ','.join([t.name for t in s.tracks]) if getattr(s, 'tracks', None) else ''
            ])
    else:
        flash('Invalid module requested.', 'error')
        return redirect(url_for('admin_dashboard'))
        
    df = pd.DataFrame(rows, columns=headers)
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Live Data')
    
    output.seek(0)
    
    filename = f"{module}_live_data.xlsx"
    try:
        log_activity(
            actor_username=current_user.username,
            role=current_user.role,
            action=f"DOWNLOAD_LIVE_DATA: {filename}",
            module="Export"
        )
    except Exception as e:
        app.logger.error(f"Failed to log live data download: {str(e)}")
    
    return send_file(
        output,
        download_name=filename,
        as_attachment=True,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

@app.route('/admin/conflict_suggestions/<int:run_id>', methods=['GET'])
@login_required
def get_conflict_suggestions(run_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        return jsonify({'error': 'Unauthorized'}), 403
    from conflict_analyzer import generate_suggestions
    suggestions = generate_suggestions(run_id)
    return jsonify({'success': True, 'data': suggestions})

@app.route('/admin/generation/<int:run_id>', methods=['GET'])
@login_required
def generation_diagnostics(run_id):
    if current_user.role not in ['admin', 'admin_jhs', 'admin_shs']:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('admin_dashboard'))
    
    run = ScheduleRun.query.get_or_404(run_id)
    
    diag_data = {}
    if run.conflict_log:
        try:
            import json
            diag_data = json.loads(run.conflict_log)
        except Exception:
            pass
            
    failed_completeness = diag_data.get('failed_completeness', [])
    trace = diag_data.get('trace', [])
    
    # Calculate missing and required from failed_completeness if available
    missing_count = 0
    if failed_completeness:
        missing_count = sum(item.get('deficit', 1) for item in failed_completeness)

    if getattr(run, 'master_data_snapshot', None):
        import json
        snap = json.loads(run.master_data_snapshot)
        
        class SnapshotEntity:
            def __init__(self, **kwargs):
                if 'is_tle' in kwargs and 'is_tle_specialization' not in kwargs:
                    kwargs['is_tle_specialization'] = kwargs['is_tle']
                self.__dict__.update(kwargs)
            def __getattr__(self, name):
                raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")
                
        all_sections = {int(k): SnapshotEntity(**v) for k, v in snap.get('sections', {}).items()}
        all_subjects = {int(k): SnapshotEntity(**v) for k, v in snap.get('subjects', {}).items()}
        all_teachers = {int(k): SnapshotEntity(**v) for k, v in snap.get('teachers', {}).items()}
        all_rooms = {int(k): SnapshotEntity(**v) for k, v in snap.get('classrooms', {}).items()}
        all_batches = {int(k): SnapshotEntity(**v) for k, v in snap.get('tle_batches', {}).items()}
        
        for batch in all_batches.values():
            batch.sections = []
        for bs_data in snap.get('tle_batch_sections', []):
            batch_id = bs_data['batch_id']
            section_id = bs_data['section_id']
            bs_proxy = SnapshotEntity(batch_id=batch_id, section_id=section_id)
            bs_proxy.section = all_sections.get(section_id)
            if batch_id in all_batches:
                all_batches[batch_id].sections.append(bs_proxy)
                
        schedules = []
        best_solution = diag_data.get('best_solution', [])
        for sch in best_solution:
            transient_sch = SnapshotEntity(
                section_id=sch.get('section_id'),
                batch_id=sch.get('batch_id'),
                subject_id=sch.get('subject_id'),
                teacher_id=sch.get('teacher_id'),
                room_id=sch.get('room_id'),
                day_of_week=sch.get('day'),
                start_time=sch.get('start', sch.get('start_time')),
                end_time=sch.get('end', sch.get('end_time')),
                is_soft_break_override=sch.get('is_soft_break_override', False)
            )
            transient_sch.section = all_sections.get(transient_sch.section_id) if transient_sch.section_id else None
            transient_sch.batch = all_batches.get(transient_sch.batch_id) if transient_sch.batch_id else None
            transient_sch.subject = all_subjects.get(transient_sch.subject_id) if transient_sch.subject_id else None
            transient_sch.teacher = all_teachers.get(transient_sch.teacher_id) if transient_sch.teacher_id else None
            transient_sch.room = all_rooms.get(transient_sch.room_id) if transient_sch.room_id else None
            
            # Additional attributes for TLE rendering that timetable renderer expects
            if transient_sch.batch_id and transient_sch.batch:
                transient_sch.concurrent_tle = [transient_sch] # mocking
                
            schedules.append(transient_sch)
            
        persisted_count = len(best_solution) # since they are backed by snapshot, we have them all
        
        # Calculate total required from snapshot
        total_required = 0
        for s in all_sections.values():
            for sub in all_subjects.values():
                if sub.grade_level == s.grade_level:
                    total_required += getattr(sub, 'meetings_per_week', 0) or 0
                    
        scheduled_count = max(0, total_required - missing_count)

        completion_pct = 0
        if total_required > 0:
            completion_pct = (scheduled_count / total_required) * 100
            
        constraint_counts = {}
        for item in trace:
            cls = item.get('classification', 'Unknown')
            constraint_counts[cls] = constraint_counts.get(cls, 0) + 1
            
        sections = list(all_sections.values())
        sections.sort(key=lambda x: (str(x.department or ""), natural_sort_key(str(x.grade_level)), natural_sort_key(x.name)))
        teachers = [t for t in all_teachers.values() if t.name.lower() != 'tba']
        teachers.sort(key=lambda x: (str(x.department or ""), natural_sort_key(x.name)))
        classrooms = list(all_rooms.values())
        classrooms.sort(key=lambda x: (str(getattr(x, 'building', "") or ""), natural_sort_key(x.name)))
        
        jhs_grades = sorted(list(set(s.grade_level for s in sections if getattr(s, 'department', '') == 'JHS')), key=natural_sort_key)
        shs_grades = sorted(list(set(s.grade_level for s in sections if getattr(s, 'department', '') == 'SHS')), key=natural_sort_key)

    else:
        schedules = get_all_active_schedules([run.id])
        persisted_count = len(schedules)
        
        # Materialize partial best_solution as transient objects if rollback occurred
        best_solution = diag_data.get('best_solution', [])
        if persisted_count == 0 and best_solution:
            from models import Schedule, TLEBatch, Section, Subject, Teacher, Classroom
            all_sections = {s.id: s for s in Section.query.all()}
            all_subjects = {s.id: s for s in Subject.query.all()}
            all_teachers = {t.id: t for t in Teacher.query.all()}
            all_rooms = {r.id: r for r in Classroom.query.all()}
            all_batches = {b.id: b for b in TLEBatch.query.all()}
            
            for sch in best_solution:
                transient_sch = Schedule(
                    section_id=sch.get('section_id'),
                    batch_id=sch.get('batch_id'),
                    subject_id=sch.get('subject_id'),
                    teacher_id=sch.get('teacher_id'),
                    room_id=sch.get('room_id'),
                    day_of_week=sch.get('day'),
                    start_time=sch.get('start', sch.get('start_time')),
                    end_time=sch.get('end', sch.get('end_time')),
                    is_soft_break_override=sch.get('is_soft_break_override', False)
                )
                if transient_sch.section_id: transient_sch.section = all_sections.get(transient_sch.section_id)
                if transient_sch.batch_id: transient_sch.batch = all_batches.get(transient_sch.batch_id)
                if transient_sch.subject_id: transient_sch.subject = all_subjects.get(transient_sch.subject_id)
                if transient_sch.teacher_id: transient_sch.teacher = all_teachers.get(transient_sch.teacher_id)
                if transient_sch.room_id: transient_sch.room = all_rooms.get(transient_sch.room_id)
                schedules.append(transient_sch)
        
        # Calculate total required from dataset to accurately reflect completeness
        sections = filter_queryset_by_department(Section.query, Section).all()
        complete_section_ids = [s.id for s in sections if s.data_status == 'Complete' or not s.data_status]
        
        from models import Subject
        subjects = Subject.query.filter(Subject.data_status.in_(['Complete', '']) | (Subject.data_status == None)).all()
        
        total_required = 0
        for s in sections:
            if s.id not in complete_section_ids: continue
            for sub in subjects:
                if sub.grade_level == s.grade_level:
                    if not sub.tracks or (s.track and s.track in sub.tracks):
                        total_required += sub.meetings_per_week or 0
    
        if persisted_count > 0:
            scheduled_count = persisted_count
        else:
            # If no rows persisted (rollback), simulate how much was scheduled before failure
            # by subtracting missing_count from total_required.
            scheduled_count = max(0, total_required - missing_count)
    
        completion_pct = 0
        if total_required > 0:
            completion_pct = (scheduled_count / total_required) * 100
            
        constraint_counts = {}
        for item in trace:
            cls = item.get('classification', 'Unknown')
            constraint_counts[cls] = constraint_counts.get(cls, 0) + 1
        sections = filter_queryset_by_department(Section.query, Section).all()
        sections.sort(key=lambda x: (str(x.department or ""), natural_sort_key(str(x.grade_level)), natural_sort_key(x.name)))
        teachers = [t for t in filter_queryset_by_department(Teacher.query, Teacher).all() if t.name.lower() != 'tba']
        teachers.sort(key=lambda x: (str(x.department or ""), natural_sort_key(x.name)))
        classrooms = filter_queryset_by_department(Classroom.query, Classroom).all()
        classrooms.sort(key=lambda x: (str(x.building or ""), natural_sort_key(x.name)))
        
        jhs_grades = sorted(list(set(s.grade_level for s in sections if s.department == 'JHS')), key=natural_sort_key)
        shs_grades = sorted(list(set(s.grade_level for s in sections if s.department == 'SHS')), key=natural_sort_key)
    
    g_start, g_end = get_global_schedule_bounds()
    mock_context = {'sections': all_sections, 'teachers': all_teachers, 'classrooms': all_rooms, 'subjects': all_subjects, 'tle_batches': all_batches} if getattr(run, 'master_data_snapshot', None) else None
    section_grids = {s.id: prepare_condensed_grid(s.id, 'section', schedules, force_start=g_start, force_end=g_end, mock_context=mock_context) for s in sections}
    teacher_grids = {t.id: prepare_condensed_grid(t.id, 'teacher', schedules, force_start=g_start, force_end=g_end, mock_context=mock_context) for t in teachers}
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    room_grids = {r.id: get_classroom_shift_grids(r, schedules, settings_dict, is_condensed=True, default_force_start=g_start, default_force_end=g_end, mock_context=mock_context) for r in classrooms}
        
    return render_template('generation_diagnostics.html', 
                           run=run, 
                           diag=diag_data,
                           scheduled_count=scheduled_count,
                           persisted_count=persisted_count,
                           missing_count=missing_count,
                           total_required=total_required,
                           completion_pct=completion_pct,
                           constraint_counts=constraint_counts,
                           failed_completeness=failed_completeness,
                           sections=sections,
                           teachers=teachers,
                           classrooms=classrooms,
                           jhs_grades=jhs_grades,
                           shs_grades=shs_grades,
                           section_grids=section_grids,
                           teacher_grids=teacher_grids,
                           room_grids=room_grids)

if __name__ == '__main__':
    app.run(host='0.0.0.0', debug=False)
