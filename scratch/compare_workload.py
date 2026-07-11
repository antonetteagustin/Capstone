import sqlite3
import pandas as pd
import numpy as np

db_path = r'c:\Users\82XM011NPH\Downloads\July 10\database.db'
conn = sqlite3.connect(db_path)

def get_actual_workload(run_id):
    query = """
    SELECT 
        t.id, t.name, t.department,
        s.start_time, s.end_time
    FROM schedule s
    JOIN teacher t ON s.teacher_id = t.id
    WHERE s.run_id = ? AND t.department = 'JHS'
    """
    df = pd.read_sql_query(query, conn, params=(run_id,))
    
    def time_to_min(t_str):
        if not t_str: return 0
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
        
    if len(df) == 0:
        return pd.DataFrame(columns=['id', 'name', 'department', 'weekly_hours'])
        
    df['duration'] = df.apply(lambda row: time_to_min(row['end_time']) - time_to_min(row['start_time']), axis=1)
    
    agg = df.groupby(['id', 'name', 'department'])['duration'].sum().reset_index()
    agg['weekly_hours'] = agg['duration'] / 60.0
    return agg

df_before = get_actual_workload(11)
df_before = df_before.rename(columns={'weekly_hours': 'hours_before'})

df_after = get_actual_workload(15)
df_after = df_after.rename(columns={'weekly_hours': 'hours_after'})

df_all = pd.merge(df_before[['id', 'name', 'department', 'hours_before']], 
                  df_after[['id', 'name', 'department', 'hours_after']], 
                  on=['id', 'name', 'department'], how='outer').fillna(0)

# We want to compare teachers who actually exist in JHS
df_all['diff'] = df_after['hours_after'] - df_before['hours_before']

print("=== WORKLOAD COMPARISON (JHS) ===")
mean_before = df_all['hours_before'].mean()
mean_after = df_all['hours_after'].mean()
std_before = df_all['hours_before'].std()
std_after = df_all['hours_after'].std()

print(f"Average Weekly Load: {mean_before:.2f}h (Before) -> {mean_after:.2f}h (After)")
print(f"Standard Deviation of Load: {std_before:.2f}h (Before) -> {std_after:.2f}h (After)")

df_all['dist_from_mean_before'] = abs(df_all['hours_before'] - mean_before)
df_all['dist_from_mean_after'] = abs(df_all['hours_after'] - mean_after)

df_all['improvement'] = df_all['dist_from_mean_before'] - df_all['dist_from_mean_after']

more_balanced = len(df_all[df_all['improvement'] > 0.1])
less_balanced = len(df_all[df_all['improvement'] < -0.1])
unchanged = len(df_all[(df_all['improvement'] <= 0.1) & (df_all['improvement'] >= -0.1)])

print(f"More balanced: {more_balanced}")
print(f"Less balanced: {less_balanced}")
print(f"Unchanged/Neutral: {unchanged}")

print("\n=== TOP 10 MOST IMPROVED (JHS) ===")
top_10 = df_all.sort_values(by='improvement', ascending=False).head(10)
for _, row in top_10.iterrows():
    print(f"{row['name']}: {row['hours_before']:.1f}h -> {row['hours_after']:.1f}h (Improvement: {row['improvement']:.2f}h)")

print("\n=== DEPARTMENTAL STD DEVIATION ===")
for dept in df_all['department'].unique():
    dept_df = df_all[df_all['department'] == dept]
    if len(dept_df) > 0:
        d_mean_before = dept_df['hours_before'].mean()
        d_mean_after = dept_df['hours_after'].mean()
        d_std_before = dept_df['hours_before'].std()
        d_std_after = dept_df['hours_after'].std()
        print(f"[{dept}] Mean: {d_mean_before:.1f}h -> {d_mean_after:.1f}h | Std Dev: {d_std_before:.2f}h -> {d_std_after:.2f}h")
