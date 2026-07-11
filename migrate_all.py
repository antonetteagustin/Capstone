import sqlite3

def migrate():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    
    # Enable foreign keys
    c.execute("PRAGMA foreign_keys = OFF;")
    
    # 1. MIGRATING TEACHER TABLE
    print("Migrating teacher table...")
    c.execute("ALTER TABLE teacher RENAME TO teacher_old;")
    new_teacher_sql = """
    CREATE TABLE teacher (
        id INTEGER NOT NULL, 
        name VARCHAR(100) NOT NULL, 
        department VARCHAR(50), 
        grade_levels VARCHAR(100), 
        max_hours_per_day INTEGER, 
        stay_window_hours INTEGER, 
        is_master BOOLEAN, 
        handle_sec_a BOOLEAN, 
        is_hybrid BOOLEAN, 
        is_active BOOLEAN, 
        preferred_days VARCHAR(20), 
        subjects VARCHAR(255), 
        data_status VARCHAR(20), 
        PRIMARY KEY (id)
    );
    """
    c.execute(new_teacher_sql)
    c.execute("""
        INSERT INTO teacher (id, name, department, grade_levels, max_hours_per_day, stay_window_hours, is_master, handle_sec_a, is_hybrid, is_active, preferred_days, subjects, data_status)
        SELECT id, name, department, grade_levels, max_hours_per_day, stay_window_hours, is_master, handle_sec_a, is_hybrid, is_active, preferred_days, subjects, data_status
        FROM teacher_old;
    """)
    c.execute("UPDATE teacher SET department = NULL WHERE department IN ('', 'UNASSIGNED', 'UNKNOWN');")
    c.execute("UPDATE teacher SET grade_levels = NULL WHERE grade_levels = '';")
    c.execute("DROP TABLE teacher_old;")

    # 2. MIGRATING CLASSROOM TABLE
    print("Migrating classroom table...")
    c.execute("ALTER TABLE classroom RENAME TO classroom_old;")
    new_classroom_sql = """
    CREATE TABLE classroom (
        id INTEGER NOT NULL, 
        name VARCHAR(50) NOT NULL, 
        room_type VARCHAR(20), 
        building VARCHAR(20), 
        data_status VARCHAR(20), 
        PRIMARY KEY (id)
    );
    """
    c.execute(new_classroom_sql)
    c.execute("""
        INSERT INTO classroom (id, name, room_type, building, data_status)
        SELECT id, name, room_type, building, data_status
        FROM classroom_old;
    """)
    c.execute("UPDATE classroom SET room_type = NULL WHERE room_type = '';")
    c.execute("UPDATE classroom SET building = NULL WHERE building = '';")
    c.execute("DROP TABLE classroom_old;")

    # 3. MIGRATING SUBJECT TABLE
    print("Migrating subject table...")
    c.execute("ALTER TABLE subject RENAME TO subject_old;")
    new_subject_sql = """
    CREATE TABLE subject (
        id INTEGER NOT NULL, 
        name VARCHAR(100) NOT NULL, 
        department VARCHAR(20), 
        requires_lab BOOLEAN, 
        duration_mins INTEGER NOT NULL, 
        meetings_per_week INTEGER, 
        lecture_sessions INTEGER, 
        lab_sessions INTEGER, 
        grade_level VARCHAR(50), 
        track VARCHAR(50), 
        is_system BOOLEAN, 
        data_status VARCHAR(20), 
        PRIMARY KEY (id)
    );
    """
    c.execute(new_subject_sql)
    c.execute("""
        INSERT INTO subject (id, name, department, requires_lab, duration_mins, meetings_per_week, lecture_sessions, lab_sessions, grade_level, track, is_system, data_status)
        SELECT id, name, department, requires_lab, duration_mins, meetings_per_week, lecture_sessions, lab_sessions, grade_level, track, is_system, data_status
        FROM subject_old;
    """)
    c.execute("UPDATE subject SET department = NULL WHERE department IN ('', 'UNASSIGNED', 'UNKNOWN');")
    c.execute("UPDATE subject SET grade_level = NULL WHERE grade_level = '';")
    c.execute("UPDATE subject SET track = NULL WHERE track = '';")
    c.execute("DROP TABLE subject_old;")

    # 4. SECTION TABLE GRADE LEVEL NULL
    print("Updating section table grade_level to NULL...")
    c.execute("UPDATE section SET grade_level = NULL WHERE grade_level = '';")
    c.execute("UPDATE section SET track = NULL WHERE track = '';")

    conn.commit()
    c.execute("PRAGMA foreign_keys = ON;")
    conn.close()
    print("Full database migration successful: all non-identifying string fields are now nullable.")

if __name__ == "__main__":
    migrate()
