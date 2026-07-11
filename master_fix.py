import re

with open('app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Change engine to xlsxwriter in export_excel
content = content.replace("with pd.ExcelWriter(output, engine='openpyxl') as writer:", "with pd.ExcelWriter(output, engine='xlsxwriter') as writer:", 2) # Replace first 2 occurrences (export_excel, export_excel_bulk)

# 2. Fix active_ids in export_pdf_bulk, export_word_bulk, export_excel_bulk
teacher_bad = r"elif view_type == 'teacher':\s+if filter_value == 'All':\s+entities = \S+?\s+elif filter_value == 'Both':\s+# Strict Dual-Presence.*?entities = \S+?\s+else:\s+active_ids = \S+?\s+entities = \S+?"
teacher_good = """elif view_type == 'teacher':
        if filter_value == 'All':
            entities = Teacher.query.filter(Teacher.name != 'TBA').order_by(Teacher.name).all()
        elif filter_value == 'Both':
            entities = Teacher.query.filter(Teacher.department == 'Both', Teacher.name != 'TBA').order_by(Teacher.name).all()
        else:
            entities = Teacher.query.filter(Teacher.department == filter_value, Teacher.name != 'TBA').order_by(Teacher.name).all()"""

classroom_bad = r"elif view_type == 'classroom':\s+if filter_value == 'All':\s+entities = \S+?\s+elif filter_value == 'Both':\s+# Strict Dual-Presence.*?entities = \S+?\s+else:\s+active_ids = \S+?\s+entities = \S+?"
classroom_good = """elif view_type == 'classroom':
        if filter_value == 'All':
            entities = Classroom.query.all()
        elif filter_value == 'Both':
            entities = Classroom.query.filter(Classroom.building == 'Both').all()
        else:
            entities = Classroom.query.filter(Classroom.building == filter_value).all()"""

def fix_function(func_name, code):
    match = re.search(r"def " + func_name + r"\(.*?\):.*?elif view_type == 'teacher':.*?elif view_type == 'classroom':.*?return send_file", code, re.DOTALL)
    if not match: return code
    func_body = match.group(0)
    
    # Replace teacher
    func_body = re.sub(teacher_bad, teacher_good, func_body, flags=re.DOTALL)
    # Replace classroom
    func_body = re.sub(classroom_bad, classroom_good, func_body, flags=re.DOTALL)
    
    # Remove if ent_sch:
    func_body = re.sub(r"ent_sch = \[.*?\]\s+if (not )?ent_sch:\s+(continue)?(    )?", "", func_body)
    
    return code.replace(match.group(0), func_body)

content = fix_function("export_pdf_bulk", content)
content = fix_function("export_word_bulk", content)
content = fix_function("export_excel_bulk", content)

with open('app.py', 'w', encoding='utf-8') as f:
    f.write(content)
