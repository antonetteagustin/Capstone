import sqlite3; import pandas as pd; conn = sqlite3.connect('database.db')
print(pd.read_sql_query("SELECT * FROM section WHERE room_id = 10", conn))
