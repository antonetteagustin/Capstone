import math

days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
# Assume J11 has 8 subjects * 4 meetings = 32 meetings, plus 1 homeroom/break? 
# Wait, J11 might have 33 or 34 meetings.
_rem = 33
_target_caps = {}
for _i, _d in enumerate(days):
    _rem_days = len(days) - _i
    _cap = int(math.ceil(_rem / _rem_days)) if _rem_days > 0 else _rem
    _target_caps[_d] = _cap
    _rem -= _cap

print(_target_caps)
