from app import app
import scheduler
from unittest.mock import patch

app.app_context().push()

original_append = list.append

def mock_append(self, item):
    if isinstance(item, dict) and item.get('reason_code') == 'OVERCAPACITY_WARNING':
        return # Skip it entirely
    original_append(self, item)

with patch('builtins.list.append', side_effect=mock_append, autospec=True):
    s,d,c,r,diag = scheduler.generate_schedule(phase='all', mode='RUN', diagnostic_mode=True, commit=False)

trace = diag.get('trace', [])
print(f"Total Sections Processed: {diag.get('performance', {}).get('sections_processed', 0)}")
print(f"Failed sections (no overcapacity): {len(set(f.get('section') for f in trace if f.get('section')))}")
print(f"Total subjects unplaced: {len(trace)}")

if trace:
    print("\n--- FIRST REAL FAILURE ---")
    print(trace[0])
else:
    print("ALL SECTIONS SUCCESSFULLY GENERATED!")
