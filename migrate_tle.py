from app import app
from models import db, Teacher, TeacherGradeLevel

def migrate():
    with app.app_context():
        # Create new tables
        db.create_all()
        print("Created new tables.")

        # Migrate Teacher grade_levels
        teachers = Teacher.query.all()
        count = 0
        for teacher in teachers:
            if teacher.grade_levels:
                levels = [l.strip() for l in teacher.grade_levels.split(',') if l.strip()]
                for level in levels:
                    # Check if mapping already exists to avoid duplicates if run multiple times
                    exists = TeacherGradeLevel.query.filter_by(teacher_id=teacher.id, grade_level=level).first()
                    if not exists:
                        tgl = TeacherGradeLevel(teacher_id=teacher.id, grade_level=level)
                        db.session.add(tgl)
                        count += 1
        db.session.commit()
        print(f"Migrated {count} teacher grade levels.")

if __name__ == '__main__':
    migrate()
