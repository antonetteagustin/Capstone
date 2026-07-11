import sys

def modify_scheduler():
    with open('c:/Users/82XM011NPH/Downloads/June 12 sana pls/scheduler.py', 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    start_idx = -1
    for i, line in enumerate(lines):
        if line.startswith("            dynamic_days_pools = {d: [] for d in days}"):
            start_idx = i
            break
            
    end_idx = -1
    for i in range(start_idx, len(lines)):
        if "if day_res is not None: " in lines[i]:
            if "current_sch.extend(day_res)" in lines[i+1] or "current_sch.extend(day_res)" in lines[i]:
                end_idx = i + 1 if "current_sch.extend" not in lines[i] else i
                break
                
    if start_idx == -1 or end_idx == -1:
        print("Could not find boundaries")
        return
        
    print(f"Found boundaries: {start_idx} to {end_idx}")
    
    # We will replace lines[start_idx:end_idx+1]
    
    # The part from total_required to overload_ratio should NOT be indented further.
    # It starts at start_idx + 1 and ends around start_idx + 26
    
    pre_loop = []
    pre_loop.append("            total_required = sum(s.duration_mins * s.meetings_per_week for s in sec_subs)\n")
    pre_loop.append("            total_available = 0\n")
    pre_loop.append("            for d in days:\n")
    pre_loop.append("                cfg_t = get_section_day_config(sec, d)\n")
    pre_loop.append("                b_mins = sum((b_e - b_s) for b_s, b_e in cfg_t['breaks'])\n")
    pre_loop.append("                total_available += (cfg_t['end'] - cfg_t['start']) - b_mins\n")
    pre_loop.append("            \n")
    pre_loop.append("            # 2. PRE-SCHEDULER CHECK: Curriculum vs Capacity\n")
    pre_loop.append("            if total_required > total_available:\n")
    pre_loop.append("                if diagnostic_mode:\n")
    pre_loop.append("                    deficit = total_required - total_available\n")
    pre_loop.append("                    sorted_subs_diag = sorted(list(sec_subs), key=lambda x: -(getattr(x, 'duration_mins', 0) * getattr(x, 'meetings_per_week', 0)))\n")
    pre_loop.append("                    top_subs = \", \".join([f\"{x.name} ({getattr(x, 'duration_mins', 0) * getattr(x, 'meetings_per_week', 0)}m)\" for x in sorted_subs_diag[:3]])\n")
    pre_loop.append("                    msg = f\"CAPACITY FAILURE: Required: {total_required}m | Available: {total_available}m | Deficit: {deficit}m | Top Contributors: {top_subs}\"\n")
    pre_loop.append("                else:\n")
    pre_loop.append("                    msg = 'Weekly curriculum demand exceeds physical shift capacity'\n")
    pre_loop.append("                current_failed.append({\n")
    pre_loop.append("                    'section': sec.name, 'dept': sec.department, 'grade': str(sec.grade_level), \n")
    pre_loop.append("                    'day': 'Week', 'reason_code': 'OVERCAPACITY_WARNING', \n")
    pre_loop.append("                    'reason': msg,\n")
    pre_loop.append("                    'reason_raw': 'Weekly curriculum demand exceeds physical shift capacity',\n")
    pre_loop.append("                    'subject': 'Multiple', 'needs_mins': total_required, 'avail_mins': total_available, 'soft_attempted': False\n")
    pre_loop.append("                })\n")
    pre_loop.append("            \n")
    pre_loop.append("            overload_ratio = total_required / total_available if total_available > 0 and total_required > total_available else 1.0\n")
    pre_loop.append("            \n")
    pre_loop.append("            from copy import deepcopy\n")
    pre_loop.append("            backup_t_busy = {t_id: {d: set(t_busy[t_id][d]) for d in days} for t_id in t_busy}\n")
    pre_loop.append("            backup_r_busy = {r_id: {d: set(r_busy[r_id][d]) for d in days} for r_id in r_busy}\n")
    pre_loop.append("            backup_sch = list(current_sch)\n")
    pre_loop.append("            backup_failed = list(current_failed)\n")
    pre_loop.append("            \n")
    pre_loop.append("            locked_teacher_idx = {s.id: 0 for s in sec_subs}\n")
    pre_loop.append("            \n")
    pre_loop.append("            while True:\n")
    pre_loop.append("                locked_sec_teachers_map = {}\n")
    pre_loop.append("                for s in sec_subs:\n")
    pre_loop.append("                    original_list = sec_teachers_map[s.id]\n")
    pre_loop.append("                    idx = locked_teacher_idx[s.id]\n")
    pre_loop.append("                    if idx < len(original_list):\n")
    pre_loop.append("                        locked_sec_teachers_map[s.id] = [original_list[idx]]\n")
    pre_loop.append("                    else:\n")
    pre_loop.append("                        locked_sec_teachers_map[s.id] = []\n")
    pre_loop.append("                \n")
    pre_loop.append("                dynamic_days_pools = {d: [] for d in days}\n")
    pre_loop.append("                sorted_subs = sorted(list(sec_subs), key=lambda s: -(s.duration_mins * s.meetings_per_week))\n")
    pre_loop.append("                \n")
    pre_loop.append("                local_failed = []\n")
    
    # We find the start of the `for s in sorted_subs:` loop
    loop_start = -1
    for i in range(start_idx, end_idx):
        if lines[i].startswith("            for s in sorted_subs:"):
            loop_start = i
            break
            
    # Modify lines inside the while loop by adding 4 spaces of indentation
    while_body = []
    for i in range(loop_start, end_idx + 1):
        line = lines[i]
        
        # Replace `sec_teachers_map` with `locked_sec_teachers_map` inside the loop where appropriate
        if "eligible_for_s = sec_teachers_map.get" in line:
            line = line.replace("sec_teachers_map", "locked_sec_teachers_map")
        if "day_res = solve_day_sequence" in line:
            line = line.replace("sec_teachers_map", "locked_sec_teachers_map")
            
        # Replace current_failed.append inside the day loops with local_failed.append
        if "current_failed.append" in line:
            line = line.replace("current_failed.append", "local_failed.append")
            
        while_body.append("    " + line)
        
    post_loop = []
    post_loop.append("\n")
    post_loop.append("                # --- END OF DAY LOOPS FOR ATTEMPT ---\n")
    post_loop.append("                teacher_failed_subs = [r['subject'] for r in local_failed if r.get('reason_code') in ('TEACHER_EXHAUSTED', 'UNRESOLVED_CONFLICT', 'FORWARD_CHECK_PRUNE')]\n")
    post_loop.append("                \n")
    post_loop.append("                can_retry = False\n")
    post_loop.append("                if teacher_failed_subs:\n")
    post_loop.append("                    for s in sec_subs:\n")
    post_loop.append("                        if s.name in teacher_failed_subs:\n")
    post_loop.append("                            if locked_teacher_idx[s.id] + 1 < len(sec_teachers_map[s.id]):\n")
    post_loop.append("                                locked_teacher_idx[s.id] += 1\n")
    post_loop.append("                                can_retry = True\n")
    post_loop.append("                \n")
    post_loop.append("                if can_retry:\n")
    post_loop.append("                    t_busy = {t_id: {d: set(backup_t_busy[t_id][d]) for d in days} for t_id in backup_t_busy}\n")
    post_loop.append("                    r_busy = {r_id: {d: set(backup_r_busy[r_id][d]) for d in days} for r_id in backup_r_busy}\n")
    post_loop.append("                    current_sch = list(backup_sch)\n")
    post_loop.append("                    current_failed = list(backup_failed)\n")
    post_loop.append("                    continue\n")
    post_loop.append("                \n")
    post_loop.append("                # If no retry possible, accept the failures and break\n")
    post_loop.append("                current_failed.extend(local_failed)\n")
    post_loop.append("                break\n")
    
    new_lines = lines[:start_idx] + pre_loop + while_body + post_loop + lines[end_idx+1:]
    
    with open('c:/Users/82XM011NPH/Downloads/June 12 sana pls/scheduler.py', 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
        
    print("Modifications written successfully!")

if __name__ == "__main__":
    modify_scheduler()
