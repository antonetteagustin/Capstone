import sqlite3

def count_rows(db_path):
    print(f'--- {db_path} ---')
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Get all tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = [r[0] for r in cursor.fetchall() if r[0] != 'sqlite_sequence']
        
        for table in sorted(tables):
            try:
                cursor.execute(f'SELECT COUNT(*) FROM "{table}"')
                count = cursor.fetchone()[0]
                print(f'{table}: {count}')
            except Exception as e:
                print(f'{table}: Error ({e})')
        conn.close()
    except Exception as e:
        print(f'Failed to open {db_path}: {e}')
    print('')

count_rows('database.db')
count_rows('database.db.bak')
