import sys
from app import app
from models import db, Section, Subject, Setting

with app.app_context():
    shs_sections = Section.query.filter_by(department='SHS').all()
    print(f"Total SHS Sections: {len(shs_sections)}")
    if not shs_sections:
        print("No SHS sections found.")
        sys.exit()
    
    subjects = Subject.query.filter_by(department='SHS').all()
    settings = {s.key: s.value for s in Setting.query.all()}
    
    def time_to_min(t_str):
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
        
    s_start = time_to_min(settings.get('shs_start', '07:30'))
    s_end = time_to_min(settings.get('shs_end', '16:30'))
    
    print(f"SHS Default Day: {s_start} to {s_end} ({s_end - s_start} mins)")
    
    for sec in shs_sections[:3]:
        sec_track_str = sec.track.name if getattr(sec, 'track', None) else ''
        print(f"\nSection: {sec.name} (Grade {sec.grade_level}, Track: {sec_track_str})")
        
        from constraints import track_match
        reqs = []
        for sub in subjects:
            sub_track_str = ','.join([t.name for t in getattr(sub, 'tracks', [])]) if getattr(sub, 'tracks', None) else ''
            if sub.grade_level in ['All SHS', sec.grade_level] and track_match(sec_track_str, sub_track_str):
                reqs.append(sub)
                
        total_sessions = sum(s.meetings_per_week for s in reqs)
        total_mins = sum(s.duration_mins * s.meetings_per_week for s in reqs)
        
        print(f"Required Subjects: {len(reqs)}")
        print(f"Total Weekly Sessions: {total_sessions}")
        print(f"Total Weekly Mins: {total_mins}")
        print(f"Average Mins/Day: {total_mins / 5}")
        
        for s in reqs:
            print(f"  - {s.name} ({s.duration_mins}m x {s.meetings_per_week})")
