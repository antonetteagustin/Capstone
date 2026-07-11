import sqlite3

def migrate():
    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    
    tables = ['teacher', 'classroom', 'section', 'subject']
    
    for table in tables:
        try:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN data_status VARCHAR(20) DEFAULT 'Complete';")
            print(f"Added data_status to {table}.")
        except Exception as e:
            print(f"Column might already exist in {table}:", e)
            
    conn.commit()
    conn.close()
    print("Migration complete.")

if __name__ == '__main__':
    migrate()
