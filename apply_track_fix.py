import os
import glob
import re

normalize_func = '''import re

def normalize_track(track_val):
    if not track_val:
        return []
    val = str(track_val)
    # Remove brackets
    val = val.replace('[', '').replace(']', '')
    # Remove quotes
    val = val.replace('"', '').replace("'", "")
    # Replace separators with comma
    val = re.sub(r'[,;/]', ',', val)
    # Split, strip, uppercase
    return [t.strip().upper() for t in val.split(',') if t.strip()]

def track_match(req_track, target_track_str):
    targets = normalize_track(target_track_str)
    if not targets or "N/A" in targets or "ALL" in targets or "NONE" in targets:
        return True
    
    reqs = normalize_track(req_track)
    if not reqs:
        return False
        
    for r in reqs:
        if r in targets:
            return True
    return False
'''

# Update constraints.py
with open('constraints.py', 'r', encoding='utf-8') as f:
    c_content = f.read()

# We need to replace the old track_match in constraints.py
# Find where track_match starts and ends.
old_track_match_start = c_content.find('import json\n\ndef track_match(')
if old_track_match_start == -1:
    old_track_match_start = c_content.find('def track_match(')

# Let's just use regex to replace it
c_content_new = re.sub(r'(import json\s+)?def track_match\(req_track, target_track_str\):.*?(?=\ndef is_subject_qualified)', normalize_func + '\n', c_content, flags=re.DOTALL)

with open('constraints.py', 'w', encoding='utf-8') as f:
    f.write(c_content_new)
print("Updated constraints.py")

# Update scheduler files
for sched in glob.glob('scheduler*.py'):
    with open(sched, 'r', encoding='utf-8') as f:
        s_content = f.read()
    
    # Check if normalize_track already exists
    if 'def normalize_track' in s_content:
        continue
    
    # Replace track_match
    s_content_new = re.sub(r'    def track_match\(req_track, target_track_str\):.*?(?=\n    def get_section_day_config)', 
    '''    def normalize_track(track_val):
        if not track_val: return []
        import re
        val = str(track_val).replace('[', '').replace(']', '').replace('"', '').replace("'", "")
        val = re.sub(r'[,;/]', ',', val)
        return [t.strip().upper() for t in val.split(',') if t.strip()]

    def track_match(req_track, target_track_str):
        targets = normalize_track(target_track_str)
        if not targets or "N/A" in targets or "ALL" in targets or "NONE" in targets: return True
        reqs = normalize_track(req_track)
        if not reqs: return False
        for r in reqs:
            if r in targets: return True
        return False
''', s_content, flags=re.DOTALL)

    with open(sched, 'w', encoding='utf-8') as f:
        f.write(s_content_new)
    print(f"Updated {sched}")

# Update app.py
with open('app.py', 'r', encoding='utf-8') as f:
    a_content = f.read()

app_old_track = """            track = str(row.get('track', '')).strip()
            if track:
                track = track.replace('/', ',').replace(';', ',')
                row['track'] = ', '.join([t.strip() for t in track.split(',') if t.strip()])"""

app_new_track = """            track = str(row.get('track', '')).strip()
            if track:
                import re
                val = track.replace('[', '').replace(']', '').replace('"', '').replace("'", "")
                val = re.sub(r'[,;/]', ',', val)
                row['track'] = ', '.join([t.strip().upper() for t in val.split(',') if t.strip()])"""

if app_old_track in a_content:
    a_content = a_content.replace(app_old_track, app_new_track)
    with open('app.py', 'w', encoding='utf-8') as f:
        f.write(a_content)
    print("Updated app.py")

