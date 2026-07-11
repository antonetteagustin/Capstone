from constraints import normalize_track, track_match
print(normalize_track('["TVL-ICT"]'))
print(track_match('TVL-ICT', '["TVL-ICT"]'))
print(normalize_track('TVL - ICT, STEM'))
print(track_match('TVL-ICT', 'TVL - ICT, STEM'))
print(track_match('STEM', 'TVL-ICT;STEM'))
