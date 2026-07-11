import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Section
import scheduler

original_get_config = scheduler.get_section_day_config

def hooked_get_section_day_config(sec, day):
    cfg = original_get_config(sec, day)
    if sec.name == 'J33' and day == 'Friday':
        print(f"[TRACE] J33 Friday Config: start={cfg['start']} ({scheduler.min_to_time(cfg['start'])}), end={cfg['end']} ({scheduler.min_to_time(cfg['end'])})")
        print(f"[TRACE] Breaks: {[(scheduler.min_to_time(b[0]), scheduler.min_to_time(b[1])) for b in cfg['breaks']]}")
    return cfg

scheduler.get_section_day_config = hooked_get_section_day_config

def run_trace():
    with app.app_context():
        print("Tracing J33 PM Friday config...")
        scheduler.generate_schedule(phase='jhs', diagnostic_mode=True, commit=False)

if __name__ == '__main__':
    run_trace()
