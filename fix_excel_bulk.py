import re

with open('app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Change engine to xlsxwriter in export_excel and export_excel_bulk
content = content.replace("with pd.ExcelWriter(output, engine='openpyxl') as writer:", "with pd.ExcelWriter(output, engine='xlsxwriter') as writer:")

# 2. Fix active_ids in export_excel_bulk (which starts around line 4153 in the latest commit)
# We will do exact string replacement to be extremely safe.

teacher_bad = """    elif view_type == 'teacher':
        if filter_value == 'All':
            entities = [t for t in Teacher.query.all() if t.name.lower() != 'tba']
        elif filter_value == 'Both':
            # Strict Dual-Presence (Intersection of JHS and SHS)
            jhs_ids = {sch.teacher_id for sch in schedules if sch.section.department == 'JHS'}
            shs_ids = {sch.teacher_id for sch in schedules if sch.section.department == 'SHS'}
            active_ids = jhs_ids.intersection(shs_ids)
            entities = [t for t in Teacher.query.filter(Teacher.id.in_(active_ids)).all() if t.name.lower() != 'tba']
        else:
            active_ids = {sch.teacher_id for sch in schedules if sch.section.department == filter_value}
            entities = [t for t in Teacher.query.filter(Teacher.id.in_(active_ids)).all() if t.name.lower() != 'tba']"""

teacher_good = """    elif view_type == 'teacher':
        if filter_value == 'All':
            entities = Teacher.query.filter(Teacher.name != 'TBA').order_by(Teacher.name).all()
        elif filter_value == 'Both':
            entities = Teacher.query.filter(Teacher.department == 'Both', Teacher.name != 'TBA').order_by(Teacher.name).all()
        else:
            entities = Teacher.query.filter(Teacher.department == filter_value, Teacher.name != 'TBA').order_by(Teacher.name).all()"""

classroom_bad = """    elif view_type == 'classroom':
        if filter_value == 'All':
            entities = Classroom.query.all()
        elif filter_value == 'Both':
            # Strict Dual-Presence (Intersection of JHS and SHS)
            jhs_ids = {sch.room_id for sch in schedules if sch.section.department == 'JHS'}
            shs_ids = {sch.room_id for sch in schedules if sch.section.department == 'SHS'}
            active_ids = jhs_ids.intersection(shs_ids)
            entities = Classroom.query.filter(Classroom.id.in_(active_ids)).all()
        else:
            active_ids = {sch.room_id for sch in schedules if sch.section.department == filter_value}
            entities = Classroom.query.filter(Classroom.id.in_(active_ids)).all()"""

classroom_good = """    elif view_type == 'classroom':
        if filter_value == 'All':
            entities = Classroom.query.all()
        elif filter_value == 'Both':
            entities = Classroom.query.filter(Classroom.building == 'Both').all()
        else:
            entities = Classroom.query.filter(Classroom.building == filter_value).all()"""

# Do the replacement explicitly for export_excel_bulk
# Since they appear multiple times, we only replace the ones in export_excel_bulk by finding the export_excel_bulk definition

bulk_func_start = content.find("def export_excel_bulk(view_type, filter_value):")
if bulk_func_start != -1:
    bulk_func_end = content.find("def download_import_template(module):", bulk_func_start)
    if bulk_func_end == -1: bulk_func_end = len(content)
    
    bulk_func_content = content[bulk_func_start:bulk_func_end]
    
    bulk_func_content = bulk_func_content.replace(teacher_bad, teacher_good)
    bulk_func_content = bulk_func_content.replace(classroom_bad, classroom_good)
    
    content = content[:bulk_func_start] + bulk_func_content + content[bulk_func_end:]
    
with open('app.py', 'w', encoding='utf-8') as f:
    f.write(content)
