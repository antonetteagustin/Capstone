import os
from app import app, db
from models import Teacher

def migrate_historical_teacher_limits():
    """
    Safely converts historical hour-based limits to minutes for all teachers.
    Assumes that any value < 24 (and > 0) is an hour value.
    Values >= 24 are assumed to already be in minutes and are skipped.
    """
    with app.app_context():
        teachers = Teacher.query.all()
        
        total_scanned = len(teachers)
        converted_count = 0
        skipped_count = 0
        errors = []

        print("Starting migration process...\n")

        for t in teachers:
            try:
                changed = False
                
                # Migrate Max Hours Per Day
                if t.max_hours_per_day is not None:
                    if 0 < t.max_hours_per_day < 24:
                        old_val = t.max_hours_per_day
                        t.max_hours_per_day = t.max_hours_per_day * 60
                        print(f"[{t.name}] Updated Max Teaching Load: {old_val} -> {t.max_hours_per_day}")
                        changed = True
                
                # Migrate Stay Window
                if t.stay_window_hours is not None:
                    if 0 < t.stay_window_hours < 24:
                        old_val = t.stay_window_hours
                        t.stay_window_hours = t.stay_window_hours * 60
                        print(f"[{t.name}] Updated Stay Window: {old_val} -> {t.stay_window_hours}")
                        changed = True
                
                if changed:
                    converted_count += 1
                else:
                    skipped_count += 1
                    
            except Exception as e:
                errors.append((t.name, str(e)))

        if converted_count > 0:
            db.session.commit()
            
        print("\n--- Migration Summary ---")
        print(f"Total teacher records scanned: {total_scanned}")
        print(f"Number of records converted:   {converted_count}")
        print(f"Number of records skipped:     {skipped_count}")
        
        if errors:
            print(f"Records that could not be migrated: {len(errors)}")
            for name, err in errors:
                print(f"  - [{name}]: {err}")
        else:
            print("Records that could not be migrated: 0")
            
        if converted_count > 0:
            print("\nSuccessfully committed changes to database.")
        else:
            print("\nNo historical teacher records required migration.")

if __name__ == '__main__':
    migrate_historical_teacher_limits()
