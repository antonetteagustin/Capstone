import os
from app import app, db
from models import ScheduleRun, Classroom, Section, Setting, Schedule
from app import get_all_active_schedules, get_classroom_shift_grids, prepare_condensed_grid, get_global_schedule_bounds
from flask import render_template_string

with app.app_context():
    print("\n--- STAGE 1: Database -> Schedule Query ---")
    active_runs = ScheduleRun.query.filter_by(is_active=True).all()
    run_ids = [r.id for r in active_runs]
    schedules = get_all_active_schedules(run_ids) if run_ids else []
    print(f"Total global schedules retrieved: {len(schedules)}")

    r = Classroom.query.order_by(Classroom.id).first()
    print(f"Testing Classroom: ID {r.id}, Name '{r.name}', Building '{r.building}'")

    print("\n--- STAGE 2: get_classroom_shift_grids() ---")
    settings_dict = {s.key: s.value for s in Setting.query.all()}
    g_start, g_end = get_global_schedule_bounds()
    
    # Simulating what get_classroom_shift_grids does:
    from app import get_sch_shift
    am_schedules = []
    pm_schedules = []
    for sch in schedules:
        if get_sch_shift(sch, settings_dict) == 'PM':
            pm_schedules.append(sch)
        else:
            am_schedules.append(sch)
    print(f"get_classroom_shift_grids splits global schedules -> am_schedules count: {len(am_schedules)}, pm_schedules count: {len(pm_schedules)}")
    print("Note: The schedules list was NOT filtered by classroom ID before splitting.")

    print("\n--- STAGE 3: prepare_condensed_grid() ---")
    # Calling prepare_condensed_grid directly on am_schedules as it happens in get_classroom_shift_grids
    am_start = settings_dict.get('jhs_am_start', '06:00')
    am_end = settings_dict.get('jhs_am_end', '12:00')
    condensed = prepare_condensed_grid(r.id, 'classroom', am_schedules, force_start=am_start, force_end=am_end)
    
    assigned_sections = condensed.get('assigned_sections')
    print(f"Type of assigned_sections: {type(assigned_sections)}")
    print(f"Length of assigned_sections: {len(assigned_sections) if assigned_sections else 0}")
    if assigned_sections:
        print(f"Actual values in assigned_sections: {[s.name for s in assigned_sections]}")
    
    print("\n--- STAGE 4: True classroom schedules vs passed data ---")
    actual_room_schedules = [s for s in schedules if s.room_id == r.id]
    actual_sections = sorted(list({s.section.name for s in actual_room_schedules if s.section}))
    print(f"Number of schedules ACTUALLY belonging to this classroom: {len(actual_room_schedules)}")
    print(f"Sections ACTUALLY assigned to this classroom: {actual_sections}")

    print("\n--- STAGE 5: Template Context & Jinja Rendering ---")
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
    
    print("Executing Jinja Render...")
    output = render_template_string(template, room_grids=room_grids, r=r)
    print("Raw HTML Output:")
    print(output.strip())
