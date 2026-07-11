import re

html = open(r'c:\Users\82XM011NPH\Downloads\June 5\templates\admin_subjects.html', encoding='utf-8').read()
form = re.search(r'<form id="editSubjectForm".*?</form>', html, re.DOTALL)
if form:
    inputs = re.findall(r'<input[^>]+name=["\']requires_lab["\'][^>]*>', form.group(0))
    print("Found requires_lab inputs in editSubjectForm:")
    for i in inputs:
        print(i)
else:
    print("Form not found")
