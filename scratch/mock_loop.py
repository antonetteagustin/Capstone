def _earliest_valid_slot(from_cursor, dur, shift_end, breaks):
    pass # not needed for this mock

cfg = {
    'start': 460, # after Homeroom
    'end': 675, # 11:15
    'breaks': [(540, 555)] # 09:00 to 09:15
}
dur_eff = 40
valid_slots = []
_scan = cfg['start']

while _scan + dur_eff <= cfg['end']:
    _in_break = any(
        not (_scan + dur_eff <= b_s or _scan >= b_e)
        for b_s, b_e in cfg['breaks']
    )
    if _in_break:
        _scan += 5
        continue
    
    valid_slots.append((_scan, _scan + dur_eff))
    _scan += dur_eff # Simulate placing a block

print(f"Number of valid academic slots found on Friday: {len(valid_slots)}")
for s, e in valid_slots:
    print(f" - {s} to {e}")
