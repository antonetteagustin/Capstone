import os
import sys

# Add app directory to path
sys.path.append(r'c:\Users\82XM011NPH\Downloads\June 5')

from app import app, db
from models import Subject
from flask import render_template

def test_render():
    with app.app_context():
        # Get first subject
        sub = Subject.query.first()
        print(f"Testing with Subject {sub.name}, requires_lab={sub.requires_lab}")
        
        # Test rendering
        html = render_template('partials/_subject_row.html', s=sub)
        print("Rendered HTML:")
        print(html)

test_render()
