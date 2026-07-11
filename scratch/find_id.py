import os

def find_id():
    for root, dirs, files in os.walk('.'):
        if 'venv' in root or '.git' in root or '__pycache__' in root: continue
        for file in files:
            if not file.endswith('.py'): continue
            path = os.path.join(root, file)
            try:
                with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = f.readlines()
                    for i, line in enumerate(lines):
                        if '.id' in line:
                            print(f"{path}:{i+1}:{line.strip()}")
            except Exception as e:
                pass

find_id()
