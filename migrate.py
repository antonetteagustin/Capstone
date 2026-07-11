import sqlite3
import os
import json

db_path = 'database.db'
if not os.path.exists(db_path):
    print('DB not found!')
    exit(1)

conn = sqlite3.connect(db_path)
c = conn.cursor()

# 1. Create Track table
c.execute('''
    CREATE TABLE IF NOT EXISTS track (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name VARCHAR(100) UNIQUE NOT NULL,
        data_status VARCHAR(20) DEFAULT 'Complete'
    )
''')

# 2. Create subject_track table
c.execute('''
    CREATE TABLE IF NOT EXISTS subject_track (
        subject_id INTEGER REFERENCES subject(id),
        track_id INTEGER REFERENCES track(id),
        PRIMARY KEY (subject_id, track_id)
    )
''')

# 3. Get tracks from settings
c.execute("SELECT value FROM setting WHERE key = 'available_tracks'")
row = c.fetchone()
if row and row[0]:
    tracks = [t.strip() for t in row[0].split(',') if t.strip()]
    for t in tracks:
        try:
            c.execute("INSERT INTO track (name) VALUES (?)", (t,))
        except sqlite3.IntegrityError:
            pass
        
# 4. Add track_id to section
try:
    c.execute("ALTER TABLE section ADD COLUMN track_id INTEGER REFERENCES track(id)")
except sqlite3.OperationalError:
    pass

# 5. Migrate data for Section
c.execute("SELECT id, track FROM section WHERE track IS NOT NULL AND track != ''")
for row in c.fetchall():
    sec_id, track_name = row
    c.execute("SELECT id FROM track WHERE name = ?", (track_name,))
    t_row = c.fetchone()
    if t_row:
        c.execute("UPDATE section SET track_id = ? WHERE id = ?", (t_row[0], sec_id))

# 6. Migrate data for Subject (JSON array of strings)
c.execute("SELECT id, track FROM subject WHERE track IS NOT NULL AND track != ''")
for row in c.fetchall():
    sub_id, track_json = row
    try:
        sub_tracks = json.loads(track_json)
        if isinstance(sub_tracks, list):
            for t_name in sub_tracks:
                if t_name == "N/A": continue
                c.execute("SELECT id FROM track WHERE name = ?", (t_name,))
                t_row = c.fetchone()
                if t_row:
                    try:
                        c.execute("INSERT INTO subject_track (subject_id, track_id) VALUES (?, ?)", (sub_id, t_row[0]))
                    except sqlite3.IntegrityError:
                        pass
    except json.JSONDecodeError:
        pass

conn.commit()
conn.close()
print('Migration completed successfully!')
