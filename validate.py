import json
import time
from app import app, db
from models import ScheduleRun
from scheduler import generate_schedule

def run_validation():
    with app.app_context():
        results = []
        for i in range(10):
            print(f"--- Running iteration {i+1}/10 ---")
            start = time.time()
            # Clear previous runs to avoid bloat if needed, but we'll just read the latest
            success, duration_gen, fails, status, diag = generate_schedule(phase='jhs')
            duration = time.time() - start
            
            latest_run = ScheduleRun.query.order_by(ScheduleRun.id.desc()).first()
            conflict_log = json.loads(latest_run.conflict_log) if latest_run.conflict_log else []
            if isinstance(conflict_log, dict):
                conflict_log = [conflict_log]
            
            # Analyze unplaceables and warnings
            unplaceables = [c for c in conflict_log if isinstance(c, dict) and c.get('reason_code', c.get('error')) != 'WARNING']
            warnings = [c for c in conflict_log if isinstance(c, dict) and c.get('reason_code', c.get('error')) == 'WARNING']
            
            zero_slack_count = sum(1 for w in warnings if 'Zero-slack' in w.get('reason', '') or 'Zero Slack' in w.get('reason', ''))
            
            results.append({
                'iteration': i+1,
                'duration': round(duration, 2),
                'success': success,
                'fails': fails,
                'unplaceables_count': len(unplaceables),
                'warnings_count': len(warnings),
                'zero_slack_warnings': zero_slack_count
            })
            print(f"Result {i+1}: Placed {success}, Failed {fails} (Unplaceables: {len(unplaceables)}, Warnings: {len(warnings)}) in {round(duration,2)}s")

        print("\n=== FINAL VALIDATION REPORT ===")
        print(f"{'Iter':<5} | {'Placed':<8} | {'Failed':<8} | {'Unplaceables':<12} | {'Warnings':<10} | {'Zero Slack':<12} | {'Time (s)':<10}")
        print("-" * 75)
        for r in results:
            print(f"{r['iteration']:<5} | {r['success']:<8} | {r['fails']:<8} | {r['unplaceables_count']:<12} | {r['warnings_count']:<10} | {r['zero_slack_warnings']:<12} | {r['duration']:<10}")

if __name__ == '__main__':
    run_validation()
