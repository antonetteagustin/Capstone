import os
import time
import json
import random
import argparse
from collections import defaultdict

from app import app
from models import db, Teacher, Classroom, Section, Subject, Setting, Schedule, ScheduleRun
from scheduler import generate_schedule
import populate_test_case

def setup_args():
    parser = argparse.ArgumentParser(description="Monte Carlo Scheduler Validation")
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--debug-dir", type=str, default="debug_artifacts")
    return parser.parse_args()

def check_consistency(schedules, instrumentation):
    # Build chronological timeline per section-subject
    # schedules have: section_id, subject_id, teacher_id, day_of_week, start_time
    # Days are standard Monday-Friday
    day_map = {"Monday": 1, "Tuesday": 2, "Wednesday": 3, "Thursday": 4, "Friday": 5}
    
    timelines = defaultdict(list)
    for sch in schedules:
        timelines[(sch.section_id, sch.subject_id)].append({
            'teacher': sch.teacher_id,
            'day': day_map.get(sch.day_of_week, 99),
            'start': sch.start_time
        })
        
    violations = []
    handoffs = 0
    
    for (sec_id, sub_id), slots in timelines.items():
        # Sort chronologically
        slots.sort(key=lambda x: (x['day'], x['start']))
        teachers_seq = [s['teacher'] for s in slots]
        
        if not teachers_seq:
            continue
            
        unique_teachers = []
        for t in teachers_seq:
            if not unique_teachers or unique_teachers[-1] != t:
                unique_teachers.append(t)
                
        if len(unique_teachers) == 1:
            # Perfect Consistency
            continue
            
        # Hand-offs occurred
        handoffs += (len(unique_teachers) - 1)
        
        # Check for oscillation [A, B, A]
        seen = set()
        oscillation = False
        for ut in unique_teachers:
            if ut in seen:
                oscillation = True
                break
            seen.add(ut)
            
        if oscillation:
            violations.append({
                "type": "OSCILLATION",
                "severity": "HARD FAIL",
                "section": sec_id,
                "subject": sub_id,
                "sequence": teachers_seq
            })
            continue
            
        # Fragmented Assignment (e.g. A, B, C)
        if len(unique_teachers) > 2:
            violations.append({
                "type": "FRAGMENTED",
                "severity": "HARD FAIL",
                "section": sec_id,
                "subject": sub_id,
                "sequence": teachers_seq
            })
            continue
            
    return violations, handoffs

def check_rollback_leaks(snapshots):
    # Group snapshots by depth
    # Find pre_branch and its matching post_branch fail
    leaks = []
    stack = []
    
    for snap in snapshots:
        if snap['type'] == 'pre_branch':
            stack.append(snap)
        elif 'fail' in snap['type']:
            if not stack:
                continue
            pre = stack.pop()
            if pre['depth'] == snap['depth']:
                # Compare maps
                if pre['map'] != snap['map']:
                    leaks.append({
                        "type": "ROLLBACK_LEAK_MAP",
                        "severity": "HARD FAIL",
                        "depth": snap['depth'],
                        "diff": f"Pre: {pre['map']} -> Post: {snap['map']}"
                    })
    return leaks

def run_monte_carlo():
    args = setup_args()
    
    if args.seed is not None:
        random.seed(args.seed)
    else:
        seed_val = random.randint(1, 999999)
        random.seed(seed_val)
        args.seed = seed_val
        
    if not os.path.exists(args.debug_dir):
        os.makedirs(args.debug_dir)
        
    print(f"Starting Monte Carlo Stability Runner")
    print(f"Base Seed: {args.seed} | Iterations: {args.iterations}")
    
    metrics = {
        'total_time': 0,
        'max_depths': [],
        'total_handoffs': 0,
        'total_violations': 0,
        'total_leaks': 0,
        'failed_seeds': []
    }
    
    with app.app_context():
        # Setup base DB once if populate_test_case is heavy, but randomness in section generation might need re-populating.
        # populate_test_case is deterministic because it doesn't use random.
        # But generate_schedule can shuffle sections if shuffle_sections=True
        populate_test_case.populate()
        
        for i in range(args.iterations):
            run_seed = args.seed + i
            random.seed(run_seed)
            
            Schedule.query.delete()
            ScheduleRun.query.delete()
            db.session.commit()
            
            instrumentation = {"snapshots": []}
            
            t0 = time.time()
            success, duration, conflicts, status, diagnostics = generate_schedule(
                phase='all', 
                diagnostic_mode=True, 
                shuffle_sections=True, 
                test_instrumentation=instrumentation
            )
            t1 = time.time()
            solve_time = t1 - t0
            
            snapshots = instrumentation.get("snapshots", [])
            max_depth = max([s.get('depth', 0) for s in snapshots]) if snapshots else 0
            metrics['max_depths'].append(max_depth)
            
            schedules = Schedule.query.all()
            
            # Analyze
            violations, handoffs = check_consistency(schedules, instrumentation)
            leaks = check_rollback_leaks(snapshots)
            
            metrics['total_time'] += solve_time
            metrics['total_handoffs'] += handoffs
            
            total_fails = len(violations) + len(leaks)
            
            print(f"[RUN {i+1}/{args.iterations}] seed={run_seed} | handoffs={handoffs} | max_depth={max_depth} | violations={total_fails} | time={solve_time:.2f}s")
            
            # Catastrophic Instability (Soft Warn)
            if max_depth > 50:
                print(f"  [SOFT WARN] Anomalous recursion depth spike detected: {max_depth}")
            if solve_time > 15.0:
                print(f"  [SOFT WARN] Solve time out-of-bounds: {solve_time:.2f}s")
                
            if total_fails > 0:
                print(f"  -> {len(violations)} Consistency Violations | {len(leaks)} Rollback Leaks")
                for v in violations:
                    print(f"     [VIOLATION] {v['type']}: Sec {v['section']} Sub {v['subject']} -> {v['sequence']}")
                for lk in leaks:
                    print(f"     [LEAK] {lk['type']} at depth {lk['depth']}")
                    
                # Serialize artifact
                metrics['failed_seeds'].append(run_seed)
                metrics['total_violations'] += len(violations)
                metrics['total_leaks'] += len(leaks)
                
                debug_file = os.path.join(args.debug_dir, f"fail_seed_{run_seed}.json")
                with open(debug_file, "w") as f:
                    json.dump({
                        "seed": run_seed,
                        "violations": violations,
                        "leaks": leaks,
                        "max_depth": max_depth,
                        "solve_time": solve_time
                    }, f, indent=2)
                print(f"  -> Dumped debug artifacts to {debug_file}")

    print("\n--- MONTE CARLO TELEMETRY ---")
    print(f"Total Iterations: {args.iterations}")
    print(f"Average Solve Time: {metrics['total_time']/args.iterations:.2f}s")
    print(f"Peak Recursion Depth: {max(metrics['max_depths']) if metrics['max_depths'] else 0}")
    print(f"Total Handoffs Executed: {metrics['total_handoffs']}")
    print(f"Total Hard Fail Violations: {metrics['total_violations']}")
    print(f"Total Rollback Leaks: {metrics['total_leaks']}")
    
    if metrics['failed_seeds']:
        print(f"\nFailed Seeds Replay Instructions:")
        for fs in metrics['failed_seeds']:
            print(f"  python test_monte_carlo.py --iterations 1 --seed {fs}")

if __name__ == "__main__":
    run_monte_carlo()
