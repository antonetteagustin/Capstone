from app import app, db
from models import Section, Teacher, Classroom, Subject, Schedule, User

with app.app_context():
    # 1. Cleanup Teachers
    t_del = Teacher.query.filter(
        (Teacher.name == None) | (Teacher.name == '') | 
        (Teacher.department == None) | (Teacher.department == '')
    ).all()
    for t in t_del:
        Section.query.filter_by(adviser_id=t.id).update({'adviser_id': None})
        Schedule.query.filter_by(teacher_id=t.id).delete()
        User.query.filter_by(role='teacher', related_id=t.id).delete()
        db.session.delete(t)
    
    # 2. Cleanup Classrooms
    c_del = Classroom.query.filter(
        (Classroom.name == None) | (Classroom.name == '') | 
        (Classroom.room_type == None) | (Classroom.room_type == '') |
        (Classroom.building == None) | (Classroom.building == '')
    ).all()
    for c in c_del:
        Section.query.filter_by(room_id=c.id).update({'room_id': None})
        Schedule.query.filter_by(room_id=c.id).delete()
        db.session.delete(c)
        
    # 3. Cleanup Sections
    s_del = Section.query.filter(
        (Section.name == None) | (Section.name == '') | 
        (Section.department == None) | (Section.department == '') |
        (Section.grade_level == None) | (Section.grade_level == '')
    ).all()
    for s in s_del:
        Schedule.query.filter_by(section_id=s.id).delete()
        db.session.delete(s)
        
    # 4. Cleanup Subjects
    sub_del = Subject.query.filter(
        (Subject.name == None) | (Subject.name == '') | 
        (Subject.department == None) | (Subject.department == '')
    ).all()
    for sub in sub_del:
        Schedule.query.filter_by(subject_id=sub.id).delete()
        db.session.delete(sub)
        
    db.session.commit()
    print(f"Deleted {len(t_del)} teachers, {len(c_del)} classrooms, {len(s_del)} sections, {len(sub_del)} subjects.")
