from app import app, db
from models import Setting, Section
app.app_context().push()

settings = {s.key: s.value for s in Setting.query.all()}
days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

def calc_capacity(dept):
    spec_enabled = settings.get(f'{dept.lower()}_special_enabled') == 'yes'
    spec_days = settings.get(f'{dept.lower()}_special_days', '').split(',')
    print(f'--- {dept} ---')
    print('Special Enabled:', spec_enabled)
    print('Special Days:', spec_days)
    
    total_cap = 0
    for d in days:
        is_spec = spec_enabled and d in spec_days
        # Let's mock a standard time for JHS/SHS.
        # JHS AM: 06:00 to 12:00 (360 mins)
        # JHS AM BREAK: 09:00 to 09:30 (30 mins)
        # Total reg JHS: 330 mins
        # JHS AM Spec: 07:00 to 11:55 (295 mins)
        # JHS AM Spec BREAK: 08:40 to 09:10 (30 mins)
        # Total spec JHS: 265 mins
        if dept == 'JHS':
            cap = 265 if is_spec else 330
        else:
            # SHS: 07:00 to 17:00 (600 mins)
            # SHS BREAK: 30 mins, SHS LUNCH: 60 mins -> 510 mins
            # SHS Spec: 07:30 to 15:30 (480 mins)
            # SHS Spec BREAK: 30 mins, SHS Spec LUNCH: 60 mins -> 390 mins
            cap = 390 if is_spec else 510
        print(f'{d}: {"SPECIAL" if is_spec else "REGULAR"} ({cap} min capacity)')
        total_cap += cap
    print(f'Total Weekly Capacity: {total_cap} min\n')

calc_capacity('JHS')
calc_capacity('SHS')
