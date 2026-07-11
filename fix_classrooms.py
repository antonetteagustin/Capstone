import re

with open('app.py', 'r', encoding='utf-8') as f:
    content = f.read()

target = """            jhs_ids = {sch.room_id for sch in schedules if sch.section.department == 'JHS'}
            shs_ids = {sch.room_id for sch in schedules if sch.section.department == 'SHS'}
            active_ids = jhs_ids.intersection(shs_ids)
            entities = Classroom.query.filter(Classroom.id.in_(active_ids)).all()
        else:
            active_ids = {sch.room_id for sch in schedules if sch.section.department == filter_value}
            entities = Classroom.query.filter(Classroom.id.in_(active_ids)).all()"""

replacement = """            jhs_ids = {int(sch.room_id) for sch in schedules if sch.section and sch.section.department == 'JHS' and sch.room_id}
            shs_ids = {int(sch.room_id) for sch in schedules if sch.section and sch.section.department == 'SHS' and sch.room_id}
            active_ids = jhs_ids.intersection(shs_ids)
            entities = Classroom.query.filter(Classroom.id.in_(list(active_ids))).all()
        else:
            active_ids = {int(sch.room_id) for sch in schedules if sch.section and sch.section.department == filter_value and sch.room_id}
            entities = Classroom.query.filter(Classroom.id.in_(list(active_ids))).all()"""

new_content = content.replace(target, replacement)
with open('app.py', 'w', encoding='utf-8') as f:
    f.write(new_content)
