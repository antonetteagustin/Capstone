import sqlite3

db_path = "c:/Users/82XM011NPH/Downloads/May 25/database.db"

def migrate():
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("ALTER TABLE teacher ADD COLUMN prioritize_section_a BOOLEAN DEFAULT 0")
        print("Successfully added prioritize_section_a to teacher table.")
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e).lower():
            print("Column prioritize_section_a already exists.")
        else:
            print(f"Error: {e}")
    conn.commit()
    conn.close()

if __name__ == "__main__":
    migrate()
