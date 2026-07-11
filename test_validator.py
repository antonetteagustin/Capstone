from app import app
from dataset_validator import run_validation
import json

with app.app_context():
    rep = run_validation()
    print('Worst Severity:', rep['worst_severity'])
    print('Total Issues:', rep['summary']['total_issues'])
    if rep['issues']:
        for i in rep['issues'][:5]:
            print(f"[{i['severity']}] {i['check']}: {i['entity']} - {i['detail']}")
