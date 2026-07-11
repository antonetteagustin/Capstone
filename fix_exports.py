import re

with open('app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Replace Teacher filtering
teacher_target = """        if filter_value == 'All':
            entities = Teacher.query.filter(Teacher.name != 'TBA').order_by(Teacher.name).all()
        elif filter_value == 'Both':
            # Strict Dual-Presence (Intersection of JHS and SHS)
            jhs_ids = {int(sch.teacher_id) for sch in schedules if sch.section and sch.section.department == 'JHS' and sch.teacher_id}
            shs_ids = {int(sch.teacher_id) for sch in schedules if sch.section and sch.section.department == 'SHS' and sch.teacher_id}
            active_ids = jhs_ids.intersection(shs_ids)
            entities = [t for t in Teacher.query.filter(Teacher.id.in_(list(active_ids))).all() if t.name.lower() != 'tba']
        else:
            active_ids = {int(sch.teacher_id) for sch in schedules if sch.section and sch.section.department == filter_value and sch.teacher_id}
            entities = [t for t in Teacher.query.filter(Teacher.id.in_(list(active_ids))).all() if t.name.lower() != 'tba']"""

teacher_replacement = """        if filter_value == 'All':
            entities = Teacher.query.filter(Teacher.name != 'TBA').order_by(Teacher.name).all()
        elif filter_value == 'Both':
            entities = Teacher.query.filter(Teacher.department == 'Both', Teacher.name != 'TBA').order_by(Teacher.name).all()
        else:
            entities = Teacher.query.filter(Teacher.department == filter_value, Teacher.name != 'TBA').order_by(Teacher.name).all()"""

content = content.replace(teacher_target, teacher_replacement)

# Replace Classroom filtering
classroom_target = """        if filter_value == 'All':
            entities = Classroom.query.all()
        elif filter_value == 'Both':
            # Strict Dual-Presence (Intersection of JHS and SHS)
            jhs_ids = {int(sch.room_id) for sch in schedules if sch.section and sch.section.department == 'JHS' and sch.room_id}
            shs_ids = {int(sch.room_id) for sch in schedules if sch.section and sch.section.department == 'SHS' and sch.room_id}
            active_ids = jhs_ids.intersection(shs_ids)
            entities = Classroom.query.filter(Classroom.id.in_(list(active_ids))).all()
        else:
            active_ids = {int(sch.room_id) for sch in schedules if sch.section and sch.section.department == filter_value and sch.room_id}
            entities = Classroom.query.filter(Classroom.id.in_(list(active_ids))).all()"""

classroom_replacement = """        if filter_value == 'All':
            entities = Classroom.query.all()
        elif filter_value == 'Both':
            entities = Classroom.query.filter(Classroom.building == 'Both').all()
        else:
            entities = Classroom.query.filter(Classroom.building == filter_value).all()"""

content = content.replace(classroom_target, classroom_replacement)

# Remove `if ent_sch:` from export_pdf_bulk loop
# Section
content = content.replace("""        if view_type == 'section':
            ent_sch = [s for s in schedules if int(s.section_id) == int(entity.id)]
            if ent_sch:""", """        if view_type == 'section':
            ent_sch = [s for s in schedules if int(s.section_id) == int(entity.id)]
            if True:""")

# Teacher
content = content.replace("""        if view_type == 'teacher':
            ent_sch = [s for s in schedules if s.teacher_id and int(s.teacher_id) == int(entity.id)]
            if ent_sch:""", """        if view_type == 'teacher':
            ent_sch = [s for s in schedules if s.teacher_id and int(s.teacher_id) == int(entity.id)]
            if True:""")

# Classroom
content = content.replace("""        if view_type == 'classroom':
            ent_sch = [s for s in schedules if s.room_id and int(s.room_id) == int(entity.id)]
            if ent_sch:""", """        if view_type == 'classroom':
            ent_sch = [s for s in schedules if s.room_id and int(s.room_id) == int(entity.id)]
            if True:""")

with open('app.py', 'w', encoding='utf-8') as f:
    f.write(content)
