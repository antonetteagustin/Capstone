from app import app
from models import Section, Setting
with app.app_context():
    target_sections = Section.query.filter(Section.name.in_(['J10', 'J27'])).all()
    settings = {s.key: s.value for s in Setting.query.all()}
    
    def get_hierarchy_keys(sec):
        gl = str(sec.grade_level).upper().replace('GRADE', '').strip()
        is_pm = settings.get(f'jhs_pm_grade_{gl}') in ['active', 'on']
        shift_rank = 1 if is_pm else 0
        domain_rank = 0 if sec.department == 'JHS' else 1
        if sec.department == 'JHS':
            block_rank = 0 if gl in ['7', '8'] else 1
        else: 
            block_rank = 0 if gl == '11' else 1
        priority_rank = 0 if sec.is_section_a else 1
        return (shift_rank, domain_rank, block_rank, priority_rank, sec.id)

    target_sections.sort(key=get_hierarchy_keys)
    for s in target_sections:
        print(s.name, get_hierarchy_keys(s))
