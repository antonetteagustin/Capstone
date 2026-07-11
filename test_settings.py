from app import app, db
from models import Setting

with app.app_context():
    settings = {s.key: s.value for s in Setting.query.all()}
    print(f"jhs_special_extra_subject: {settings.get('jhs_special_extra_subject', 'Homeroom')}")
    print(f"shs_special_extra_subject: {settings.get('shs_special_extra_subject', 'Homeroom')}")
