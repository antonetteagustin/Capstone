import re

with open('app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Fix Teacher logic in export_excel_bulk
teacher_target = re.compile(r"elif view_type == 'teacher':.*?elif view_type == 'classroom':", re.DOTALL)
teacher_repl = """elif view_type == 'teacher':
        if filter_value == 'All':
            entities = Teacher.query.filter(Teacher.name != 'TBA').order_by(Teacher.name).all()
        elif filter_value == 'Both':
            entities = Teacher.query.filter(Teacher.department == 'Both', Teacher.name != 'TBA').order_by(Teacher.name).all()
        else:
            entities = Teacher.query.filter(Teacher.department == filter_value, Teacher.name != 'TBA').order_by(Teacher.name).all()
    elif view_type == 'classroom':"""

content = teacher_target.sub(teacher_repl, content)

# Fix Classroom logic in export_excel_bulk
classroom_target = re.compile(r"elif view_type == 'classroom':\n\s*if filter_value == 'All':\n\s*entities = Classroom.query.all\(\)\n\s*elif filter_value == 'Both':\n\s*# Strict Dual-Presence.*?entities = Classroom.query.filter\(Classroom.id.in_\(active_ids\)\).all\(\)\n\s*else:\n\s*active_ids = \{sch.room_id for sch in schedules if sch.section.department == filter_value\}\n\s*entities = Classroom.query.filter\(Classroom.id.in_\(active_ids\)\).all\(\)", re.DOTALL)
classroom_repl = """elif view_type == 'classroom':
        if filter_value == 'All':
            entities = Classroom.query.all()
        elif filter_value == 'Both':
            entities = Classroom.query.filter(Classroom.building == 'Both').all()
        else:
            entities = Classroom.query.filter(Classroom.building == filter_value).all()"""

content = classroom_target.sub(classroom_repl, content)

with open('app.py', 'w', encoding='utf-8') as f:
    f.write(content)
