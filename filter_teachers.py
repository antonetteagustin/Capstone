import re

files = [r'c:\Users\82XM011NPH\Downloads\May 25\app.py', r'c:\Users\82XM011NPH\Downloads\May 25\scheduler.py']

for filepath in files:
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
        
    # Replace Teacher.query.all() that are assigned to teachers
    # We'll use regex to find: `teachers = Teacher.query.all()` and replace with `teachers = [t for t in Teacher.query.all() if t.name.lower() not in ('tba', 'teaching both')]`
    content = re.sub(r'teachers = Teacher\.query\.all\(\)', r"teachers = [t for t in Teacher.query.all() if t.name.lower() not in ('tba', 'teaching both')]", content)
    
    # Replace all_teachers
    content = re.sub(r'all_teachers = Teacher\.query\.all\(\)', r"all_teachers = [t for t in Teacher.query.all() if t.name.lower() not in ('tba', 'teaching both')]", content)
    
    # Replace existing lists with t.name != 'TBA' -> t.name.lower() not in ('tba', 'teaching both')
    content = re.sub(r"if t\.name != 'TBA'", r"if t.name.lower() not in ('tba', 'teaching both')", content)
    content = re.sub(r"if t\.name !='TBA'", r"if t.name.lower() not in ('tba', 'teaching both')", content)

    # In scheduler.py: teachers = list(Teacher.query.all()) -> teachers = [t for t in Teacher.query.all() if t.name.lower() not in ('tba', 'teaching both')]
    content = re.sub(r'teachers = list\(Teacher\.query\.all\(\)\)', r"teachers = [t for t in Teacher.query.all() if t.name.lower() not in ('tba', 'teaching both')]", content)
    
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)
        
print("Replacement script completed.")
