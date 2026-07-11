import sys
import json
from app import app
import scheduler

app.app_context().push()

# Run the schedule generation but hook into J34
sections, days, current_failed, unresolved_constraints, diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)

# Get J34's result
j34_res = None
for s in sections:
    if s.name == 'J34':
        print("Found J34")
        break

trace = diag.get('trace', [])
j34_fails = [f for f in trace if f.get('section') == 'J34']
print("J34 Fails:")
for f in j34_fails:
    print(f)

# The failure is UNRESOLVED_CONFLICT -> Lookahead pruning: Araling Panlipunan has no valid slots remaining
# Let's inspect J34's subjects and assignments.
# Wait, generate_schedule doesn't return the full schedule state unless we extract it.
# Let's import the models to query AP teacher for J34.
from models import Section, Subject, Teacher

j34 = Section.query.filter_by(name='J34').first()
subjects = Subject.query.filter_by(department='JHS', grade_level=10).all()

# Find Araling Panlipunan
ap = next((s for s in subjects if s.name == 'Araling Panlipunan'), None)
if ap:
    print(f"AP ID: {ap.id}")
    eligible = [t for t in Teacher.query.all() if ap.name.strip() in [s_name.strip() for s_name in (t.subjects or '').split(',')] and ('10' in t.grade_levels or t.grade_levels == 'All')]
    print(f"Eligible AP teachers for Grade 10: {[t.name for t in eligible]}")
    
# Let's dump J34's Friday config
cfg = scheduler.get_section_day_config(j34, 'Friday')
print(f"J34 Friday Config: {cfg}")
