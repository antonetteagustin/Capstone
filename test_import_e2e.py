import os
import io
import pandas as pd
from app import app, db, User, Teacher, Classroom, Section, Subject

def get_admin_client():
    client = app.test_client()
    return client

def login(client):
    with client.session_transaction() as sess:
        sess['_user_id'] = '1'
        sess['_fresh'] = True

def test_module(client, module_name, headers, row_data, model_cls):
    print(f"\\n--- Testing {module_name.upper()} ---")
    login(client)
    
    with app.app_context():
        # Clear the table
        model_cls.query.delete()
        db.session.commit()

    # 1. Excel Upload
    df = pd.DataFrame([row_data], columns=headers)
    excel_io = io.BytesIO()
    with pd.ExcelWriter(excel_io, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False)
    excel_io.seek(0)

    # Preview Excel
    resp1 = client.post(f'/admin/import/{module_name}/preview', data={'file': (excel_io, 'test.xlsx')}, content_type='multipart/form-data')
    if not resp1.is_json:
        print("Excel Preview Error:", resp1.data)
        return
    data = resp1.json['data']
    
    # Confirm Excel
    resp2 = client.post(f'/admin/import/{module_name}/confirm', json={'data': data})
    excel_success = resp2.json.get('success', False)
    
    with app.app_context():
        obj = model_cls.query.first()
        excel_dict = obj.__dict__.copy() if obj else {}
        if '_sa_instance_state' in excel_dict: del excel_dict['_sa_instance_state']
        if 'id' in excel_dict: del excel_dict['id']
        if 'created_at' in excel_dict: del excel_dict['created_at']
        if 'updated_at' in excel_dict: del excel_dict['updated_at']
        
        # Clear again
        model_cls.query.delete()
        db.session.commit()

    # 2. Paste Text
    # Emulate spreadsheet copy/paste: tabs between columns
    text_data = "\t".join([str(x) for x in row_data])
    
    # Preview Text
    resp3 = client.post(f'/admin/import/{module_name}/preview', data={'text_data': text_data})
    data3 = resp3.json['data']
    
    # Confirm Text
    resp4 = client.post(f'/admin/import/{module_name}/confirm', json={'data': data3})
    text_success = resp4.json.get('success', False)

    with app.app_context():
        obj2 = model_cls.query.first()
        text_dict = obj2.__dict__.copy() if obj2 else {}
        if '_sa_instance_state' in text_dict: del text_dict['_sa_instance_state']
        if 'id' in text_dict: del text_dict['id']
        if 'created_at' in text_dict: del text_dict['created_at']
        if 'updated_at' in text_dict: del text_dict['updated_at']

    identical = (excel_dict == text_dict)
    
    print(f"* Excel upload works: {'YES' if excel_success and excel_dict else 'NO'}")
    print(f"* Paste Text works: {'YES' if text_success and text_dict else 'NO'}")
    print(f"* Database records identical: {'YES' if identical else 'NO'}")
    if not identical:
        print("Excel DB:", excel_dict)
        print("Paste DB:", text_dict)

if __name__ == '__main__':
    client = get_admin_client()
    
    # SUBJECTS
    test_module(client, 'subjects',
        ['Subject Name', 'Department', 'Duration', 'Requires Lab', 'TLE Specialization', 'Meetings Per Week', 'Grade Level', 'Track'],
        ['Test Subject', 'JHS', 60, 'No', 'No', 4, 7, ''],
        Subject
    )
    
    # TEACHERS
    test_module(client, 'teachers',
        ['Name', 'Department', 'Is Master', 'Max Hours', 'Stay Window', 'Handle Sec A', 'Preferred Days', 'Subjects', 'Grade Levels'],
        ['Test Teacher', 'JHS', 'No', 6, 8, 'Yes', 'M,T,W,Th,F', 'Math', '7,8'],
        Teacher
    )
    
    # CLASSROOMS
    test_module(client, 'classrooms',
        ['Room Name', 'Building', 'Type'],
        ['Test Room', 'Both', 'Room'],
        Classroom
    )
    
    # SECTIONS
    # Note: Sections need valid adviser and room
    with app.app_context():
        Teacher.query.delete()
        Classroom.query.delete()
        Section.query.delete()
        db.session.add(Teacher(name='Test Teacher'))
        db.session.add(Classroom(name='Test Room'))
        db.session.commit()
    
    test_module(client, 'sections',
        ['Section Name', 'Department', 'Grade Level', 'Track', 'Adviser', 'Room', 'Is Section A'],
        ['Test Section', 'JHS', 7, '', 'Test Teacher', 'Test Room', 'No'],
        Section
    )
