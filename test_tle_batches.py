from app import app, db
from models import Subject, TLEBatch, TLEBatchSection

with app.app_context():
    batches = TLEBatch.query.all()
    print("--- TLE Batches ---")
    for b in batches:
        print(f"Batch: {b.name} (Grade {b.grade_level})")
        secs = [bs.section.name for bs in b.sections]
        print(f"  Sections: {secs}")
