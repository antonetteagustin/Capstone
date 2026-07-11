import os
import glob
import re

normalize_func = r'''import re

def normalize_track(track_val):
    if not track_val:
        return []
    val = str(track_val).upper()
    # Remove brackets
    val = val.replace('[', '').replace(']', '')
    # Remove quotes
    val = val.replace('"', '').replace("'", "")
    # Replace separators with comma
    val = re.sub(r'[,;/]', ',', val)
    
    # Specific normalization for TVL-ICT variants
    val = re.sub(r'\bTVL\s*[-_]?\s*ICT\b', 'TVL-ICT', val)
    
    # Split, strip, uppercase
    return [t.strip() for t in val.split(',') if t.strip()]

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

c_content_new = re.sub(r'(import json\s+)?def track_match\(req_track, target_track_str\):.*?(?=\ndef is_subject_qualified)', lambda m: normalize_func + '\n', c_content, flags=re.DOTALL)

with open('constraints.py', 'w', encoding='utf-8') as f:
    f.write(c_content_new)
print("Updated constraints.py")

scheduler_new_logic = r'''    def normalize_track(track_val):
        if not track_val: return []
        import re
        val = str(track_val).upper().replace('[', '').replace(']', '').replace('"', '').replace("'", "")
        val = re.sub(r'[,;/]', ',', val)
        val = re.sub(r'\bTVL\s*[-_]?\s*ICT\b', 'TVL-ICT', val)
        return [t.strip() for t in val.split(',') if t.strip()]

    def track_match(req_track, target_track_str):
        targets = normalize_track(target_track_str)
        if not targets or "N/A" in targets or "ALL" in targets or "NONE" in targets: return True
        reqs = normalize_track(req_track)
        if not reqs: return False
        for r in reqs:
            if r in targets: return True
        return False
'''

# Update scheduler files
for sched in glob.glob('scheduler*.py'):
    with open(sched, 'r', encoding='utf-8') as f:
        s_content = f.read()
    
    s_content_new = re.sub(r'    def normalize_track.*?def track_match.*?return False\n', lambda m: scheduler_new_logic, s_content, flags=re.DOTALL)

    with open(sched, 'w', encoding='utf-8') as f:
        f.write(s_content_new)
    print(f"Updated {sched}")

# Update app.py
with open('app.py', 'r', encoding='utf-8') as f:
    a_content = f.read()

app_old_track = """            track = str(row.get('track', '')).strip().upper()
            if track:
                import re
                val = track.replace('[', '').replace(']', '').replace('"', '').replace("'", "")
                val = re.sub(r'[,;/]', ',', val)
                val = re.sub(r'\\bTVL\\s*[-_]?\\s*ICT\\b', 'TVL-ICT', val)
                row['track'] = ', '.join([t.strip() for t in val.split(',') if t.strip()])"""

app_new_track = """            track = str(row.get('track', '')).strip().upper()
            if track:
                import re
                val = track.replace('[', '').replace(']', '').replace('"', '').replace("'", "")
                val = re.sub(r'[,;/]', ',', val)
                val = re.sub(r'\\bTVL\\s*[-_]?\\s*ICT\\b', 'TVL-ICT', val)
                row['track'] = ', '.join([t.strip() for t in val.split(',') if t.strip()])"""

if app_old_track in a_content:
    # Just in case it was already replaced
    pass

