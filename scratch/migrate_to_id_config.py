import sys
import os
import json

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Subject

def run_migration():
    sem1_names = {
        "OralCom", "KOMPAN", "Gen Math", "Earth and Life Science", 
        "PerDev", "PEH 1", "E-Tech", "Gen Bio 1", "Intro to WRB", 
        "Disciplines and ISS", "CSS", "Programming", "Gen Phy 1",
        "Pre-Cal", "Research in Daily Life 1"
    }
    sem2_names = {
        "Reading and Writing", "Pagbasa at Pagsusuri", "Stat and Prob", 
        "Physical Science", "PEH 2", "PEH 3", "PEH 4", "Gen Bio 2", 
        "Gen Phy 2", "Research in Daily Life 2", "Disciplines and ASS", 
        "Work Immersion", "Basic Cal", "MIL", "EAPP", "Practical Research 1", "Practical Research 2"
    }

    config = {
        "SHS": {
            "SEM1": [],
            "SEM2": []
        }
    }

    with app.app_context():
        shs_subs = Subject.query.filter_by(department='SHS').all()
        for sub in shs_subs:
            # Skip special subjects with no typical meetings
            if getattr(sub, 'meetings_per_week', 1) == 0:
                continue
            
            name = sub.name.strip()
            if name in sem1_names:
                config["SHS"]["SEM1"].append(sub.id)
            elif name in sem2_names:
                config["SHS"]["SEM2"].append(sub.id)
            else:
                print(f"WARNING: Subject {name} (ID: {sub.id}) not explicitly mapped in legacy dictionary.")
                # We won't map it here to properly test the FAIL-FAST logic later
        
        # Write config
        config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'curriculum_config.json')
        with open(config_path, 'w') as f:
            json.dump(config, f, indent=4)
        
        print(f"Migration successful. Config written to {config_path}")

if __name__ == '__main__':
    run_migration()
