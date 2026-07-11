import os
import glob

def fix_files():
    count = 0
    for f in glob.glob('*.py'):
        try:
            with open(f, 'r', encoding='utf-8') as file:
                content = file.read()
            
            if 'def check_subject_semester' in content:
                modified = False
                
                old_str4 = """        # Active Semester Filtering is bypassed to load all subjects together
        return True, None"""
                new_str4 = """        # Active Semester Filtering is bypassed to load all subjects together
        return True, None"""

                if old_str4 in content:
                    content = content.replace(old_str4, new_str4)
                    modified = True
                
                # Check for variations in single quotes vs double quotes
                old_str5 = old_str4.replace('"', "'")
                if old_str5 in content:
                    content = content.replace(old_str5, new_str4)
                    modified = True
                    
                if modified:
                    with open(f, 'w', encoding='utf-8') as file:
                        file.write(content)
                    print(f"Fixed {f}")
                    count += 1
        except Exception as e:
            pass
    print(f"Fixed {count} files.")

if __name__ == '__main__':
    fix_files()
