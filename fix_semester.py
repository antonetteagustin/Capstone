import os
import glob

def fix_files():
    for f in glob.glob('*.py'):
        try:
            with open(f, 'r', encoding='utf-8') as file:
                content = file.read()
            
            if 'def check_subject_semester' in content:
                # The exact pattern varies slightly, let's just find the block and replace it
                old_str1 = """        # If subject is explicitly mapped to a semester, allow it regardless of active semester
        # Semester logic is deferred to the scheduling prioritization layer
        if sub.id in sem1_ids or sub.id in sem2_ids:
            return True, None"""
            
                old_str2 = """        # If subject is explicitly mapped to a semester, allow it regardless of active semester
        # Semester logic is deferred to the scheduling prioritization layer
        if sub.id in sem1_ids or sub.id in sem2_ids:
            return True, None"""
                
                new_str = """        # If subject is explicitly mapped to a semester, allow it regardless of active semester
        # Semester logic is deferred to the scheduling prioritization layer
        if sub.id in sem1_ids or sub.id in sem2_ids:
            return True, None"""

                modified = False
                if old_str1 in content:
                    content = content.replace(old_str1, new_str)
                    modified = True
                if old_str2 in content:
                    content = content.replace(old_str2, new_str)
                    modified = True

                # Handle variations without None (from other files if any)
                old_str3 = """        return True, None"""
                new_str3 = """        return True, None"""
                if old_str3 in content:
                    content = content.replace(old_str3, new_str3)
                    modified = True
                    
                if modified:
                    with open(f, 'w', encoding='utf-8') as file:
                        file.write(content)
                    print(f"Fixed {f}")
        except Exception as e:
            pass

if __name__ == '__main__':
    fix_files()
