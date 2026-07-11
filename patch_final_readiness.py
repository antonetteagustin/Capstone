import sys

with open('scheduler.py', 'r') as f:
    code = f.read()

# 1. Fix Cross-Day Rebalancing State Leakage
old_rebalance = """                                        shifted = False
                                        shift_count = getattr(sub, '_rebalance_shifts', 0)
                                        if shift_count < 2:"""
new_rebalance = """                                        shifted = False
                                        shift_key = f"{sec.id}_{sub.id}"
                                        if not hasattr(scheduler, '_shift_track'):
                                            scheduler._shift_track = {}
                                        shift_count = scheduler._shift_track.get(shift_key, 0)
                                        if shift_count < 2:"""
code = code.replace(old_rebalance, new_rebalance)

old_rebalance_inc = """                                                    dynamic_days_pools.setdefault(nd, []).append(sub)
                                                    sub._rebalance_shifts = shift_count + 1
                                                    shifted = True"""
new_rebalance_inc = """                                                    dynamic_days_pools.setdefault(nd, []).append(sub)
                                                    scheduler._shift_track[shift_key] = shift_count + 1
                                                    shifted = True"""
code = code.replace(old_rebalance_inc, new_rebalance_inc)


# 2. Fix Distributor Teacher Saturation Penalty (Exponential Shift Protection)
old_sat = """                                teacher_sat_penalty = (avg_teacher_load_on_day / max_daily_cap) * 200"""
new_sat = """                                teacher_sat_penalty = ((avg_teacher_load_on_day / max_daily_cap) ** 3) * 5000"""
code = code.replace(old_sat, new_sat)

# Ensure consistent determinism across runs by using a fixed seed during sorting or hashing
# Actually, the python hash randomization can't be turned off from inside the script easily,
# but our fixes should make the algorithm robust against hash randomization.

with open('scheduler.py', 'w') as f:
    f.write(code)

print("Applied final readiness patches.")
