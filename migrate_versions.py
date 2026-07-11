import sqlite3
import os

basedir = os.path.abspath(os.path.dirname(__file__))
db_path = os.path.join(basedir, 'database.db')

def run_migration():
    if not os.path.exists(db_path):
        print(f"Database not found at {db_path}")
        return
        
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("ALTER TABLE subject ADD COLUMN data_version INTEGER DEFAULT 1 NOT NULL;")
        conn.commit()
        print("Successfully added data_version to subject table.")
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e):
            print("Column data_version already exists.")
        else:
            print(f"Error: {e}")
    finally:
        conn.close()

if __name__ == '__main__':
    run_migration()
