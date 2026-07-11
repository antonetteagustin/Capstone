import os
from app import app
from flask import render_template_string
from models import ScheduleRun, Classroom, Setting
from app import get_all_active_schedules, get_classroom_shift_grids, get_global_schedule_bounds

with app.app_context():
    active_runs = ScheduleRun.query.filter_by(is_active=True).all()
    run_ids = [r.id for r in active_runs]
    schedules = get_all_active_schedules(run_ids) if run_ids else []
    
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    g_start, g_end = get_global_schedule_bounds()
    
    r = Classroom.query.filter_by(building='JHS').first()
    room_grids = {r.id: get_classroom_shift_grids(r, schedules, settings_dict, is_condensed=True, default_force_start=g_start, default_force_end=g_end)}
    
    template = """
    {% set ns = namespace(am=[], pm=[], other=[]) %}
    {% for g in room_grids[r.id] %}
        {% if g.shift == 'AM Shift' %}
            {% set ns.am = g.grid.assigned_sections %}
        {% elif g.shift == 'PM Shift' %}
            {% set ns.pm = g.grid.assigned_sections %}
        {% else %}
            {% set ns.other = g.grid.assigned_sections %}
        {% endif %}
    {% endfor %}
    <div id="output">
        {% if ns.am or ns.pm %}
            {% if ns.am %}AM: {{ ns.am | map(attribute='name') | join(' • ') }}{% endif %}
            {% if ns.am and ns.pm %} | {% endif %}
            {% if ns.pm %}PM: {{ ns.pm | map(attribute='name') | join(' • ') }}{% endif %}
        {% elif ns.other %}
            {{ ns.other | map(attribute='name') | join(' • ') }}
        {% else %}
            Unassigned
        {% endif %}
    </div>
    """
    
    print("HTML Output:")
    print(render_template_string(template, room_grids=room_grids, r=r))
