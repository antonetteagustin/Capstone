import sqlite3

def migrate():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    
    # 1. Rename existing table
    c.execute("ALTER TABLE section RENAME TO section_old;")
    
    # 2. Create new table with nullable=True for department
    # Let's get the exact schema of section_old
    c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='section_old';")
    old_sql = c.fetchone()[0]
    
    # Replace NOT NULL with nothing for department
    # old_sql looks something like: ... department VARCHAR(20) NOT NULL, ...
    # We will just construct it manually to be safe.
    
    new_sql = """
    CREATE TABLE section (
        id INTEGER NOT NULL, 
        name VARCHAR(50) NOT NULL, 
        department VARCHAR(20), 
        grade_level VARCHAR(20) NOT NULL, 
        track VARCHAR(50), 
        adviser_id INTEGER, 
        room_id INTEGER, 
        is_section_a BOOLEAN DEFAULT 0, 
        data_status VARCHAR(20), 
        PRIMARY KEY (id), 
        UNIQUE (name), 
        FOREIGN KEY(adviser_id) REFERENCES teacher (id), 
        FOREIGN KEY(room_id) REFERENCES classroom (id), 
        UNIQUE (adviser_id)
    );
    """
    c.execute(new_sql)
    
    # 3. Copy data
    c.execute("""
        INSERT INTO section (id, name, department, grade_level, track, adviser_id, room_id, is_section_a, data_status)
        SELECT id, name, department, grade_level, track, adviser_id, room_id, is_section_a, data_status
        FROM section_old;
    """)
    
    # 4. Update UNASSIGNED or empty to NULL
    c.execute("UPDATE section SET department = NULL WHERE department IN ('', 'UNASSIGNED', 'UNKNOWN');")
    
    # 5. Drop old table
    c.execute("DROP TABLE section_old;")
    
    conn.commit()
    conn.close()
    print("Migration successful: section.department is now nullable.")

if __name__ == "__main__":
    migrate()
