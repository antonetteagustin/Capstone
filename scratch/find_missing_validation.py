import os
import re

def search_files(directory):
    pattern1 = re.compile(r'(\w+)\s*=\s*(Teacher|Subject|Section|Classroom)\.query\.get\(')
    
    for root, dirs, files in os.walk(directory):
        for file in files:
            if not file.endswith('.py'):
                continue
            path = os.path.join(root, file)
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
                for i, line in enumerate(lines):
                    match = pattern1.search(line)
                    if match:
                        var_name = match.group(1)
                        for j in range(i, min(i+20, len(lines))):
                            if f'{var_name}.id' in lines[j]:
                                none_check = False
                                for k in range(i, j+1):
                                    if f'if {var_name}' in lines[k] or f'if not {var_name}' in lines[k] or f'{var_name} is None' in lines[k] or f'{var_name} is not None' in lines[k] or 'try:' in lines[k] or 'except' in lines[k]:
                                        none_check = True
                                if not none_check:
                                    print(f"File: {file}, Line: {i+1}")
                                    print(f"Found: {line.strip()}")
                                    print(f"Usage: {lines[j].strip()}\n")

if __name__ == '__main__':
    search_files('.')
