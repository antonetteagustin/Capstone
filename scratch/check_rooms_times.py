import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from app import app
from models import Subject, Section

with app.app_context():
    sec = Section.query.filter_by(name='J6').first()
    # Assuming shift is missing, I'll print adviser and room
    print(f"J6 Adviser: {sec.adviser.name if sec.adviser else None}, Room: {sec.room.name if sec.room else None}")
    
    mapeh = Subject.query.filter_by(name='MAPEH', grade_level='7,8,9,10', department='JHS').first()
    if not mapeh: # maybe it was 7,8,9,10, let's just query by name
        mapeh = Subject.query.filter_by(name='MAPEH', department='JHS').first()
    if mapeh:
        print(f"MAPEH - Requires lab: {mapeh.requires_lab}, Lab room: {mapeh.lab_room.name if mapeh.lab_room else None}")
        
    values = Subject.query.filter_by(name='Values Education', department='JHS').first()
    if values:
        print(f"Values Education - Requires lab: {values.requires_lab}, Lab room: {values.lab_room.name if values.lab_room else None}")
