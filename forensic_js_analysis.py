"""
FORENSIC BULK EDIT — JS EXECUTION ORDER STATIC ANALYSIS
Determines which handleBulkEditClick is active at runtime for each module.
"""
import sys
import re

def analyze_js(filepath, module_name):
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()

    # Find all function declarations and window assignments for handleBulkEditClick
    fn_decl = [(m.start(), m.group()) for m in re.finditer(
        r'function\s+handleBulkEditClick\s*\([^)]*\)\s*\{', content)]
    win_assign = [(m.start(), m.group()) for m in re.finditer(
        r'window\.handleBulkEditClick\s*=', content)]
    
    # Find all script block boundaries
    script_starts = [m.start() for m in re.finditer(r'<script[^>]*>', content)]
    script_ends   = [m.start() for m in re.finditer(r'</script>', content)]
    
    print(f"\n{'='*60}")
    print(f"MODULE: {module_name}")
    print(f"File: {filepath}")
    print(f"{'='*60}")

    print(f"\n  Function declarations 'function handleBulkEditClick(...)':") 
    if not fn_decl:
        print("    NONE FOUND")
    for pos, match in fn_decl:
        line_num = content[:pos].count('\n') + 1
        # Get what's in the function signature
        snippet = content[pos:pos+120].replace('\r','').replace('\n',' ')
        print(f"    Line {line_num}: {snippet[:100]}")
        # Determine which script block
        sb = None
        for i, (ss, se) in enumerate(zip(script_starts, script_ends)):
            if ss <= pos <= se:
                sb = i+1
                break
        print(f"    -> In <script> block #{sb}")

    print(f"\n  window.handleBulkEditClick assignments:")
    if not win_assign:
        print("    NONE FOUND")
    for pos, match in win_assign:
        line_num = content[:pos].count('\n') + 1
        snippet = content[pos:pos+100].replace('\r','').replace('\n',' ')
        print(f"    Line {line_num}: {snippet[:100]}")
        sb = None
        for i, (ss, se) in enumerate(zip(script_starts, script_ends)):
            if ss <= pos <= se:
                sb = i+1
                break
        print(f"    -> In <script> block #{sb}")

    # Find originalHandleBulkEditClick references
    orig_refs = [(m.start(), m.group()) for m in re.finditer(
        r'originalHandleBulkEditClick', content)]
    print(f"\n  'originalHandleBulkEditClick' references: {len(orig_refs)}")
    for pos, _ in orig_refs:
        ln = content[:pos].count('\n') + 1
        snippet = content[pos:pos+80].replace('\r','').replace('\n',' ')
        print(f"    Line {ln}: {snippet}")

    # Determine execution order
    print(f"\n  EXECUTION ORDER ANALYSIS:")
    all_events = []
    for pos, match in fn_decl:
        ln = content[:pos].count('\n') + 1
        all_events.append((pos, 'FN_DECL', ln, match[:60]))
    for pos, match in win_assign:
        ln = content[:pos].count('\n') + 1
        all_events.append((pos, 'WIN_ASSIGN', ln, match[:60]))
    all_events.sort(key=lambda x: x[0])
    
    for _, evtype, ln, snippet in all_events:
        print(f"    [{evtype}] Line {ln}: {snippet}")
    
    if fn_decl:
        last_fn = max(fn_decl, key=lambda x: x[0])
        last_fn_line = content[:last_fn[0]].count('\n') + 1
        # Get function params
        params = re.search(r'function\s+handleBulkEditClick\s*\(([^)]*)\)', last_fn[1])
        param_str = params.group(1).strip() if params else '?'
        print(f"\n  FINAL window.handleBulkEditClick = function({param_str}) at Line {last_fn_line}")
        if param_str == '':
            print("  => NO PARAMETERS — cannot receive 'btn', cannot do card-scoped selection")
            print("  => This is the NO-OP version")
        else:
            print(f"  => Has parameter: '{param_str}'")

    # Check if handleBulkEditClick is called from buttons
    btn_calls = [(m.start(), m.group()) for m in re.finditer(
        r'onclick=["\']handleBulkEditClick\([^)]*\)["\']', content)]
    print(f"\n  Button onclick='handleBulkEditClick(...)' calls: {len(btn_calls)}")
    for pos, match in btn_calls[:5]:
        ln = content[:pos].count('\n') + 1
        print(f"    Line {ln}: {match}")

    # Check for duplicate form id="bulkForm"
    bulk_forms = [(m.start(), m.group()) for m in re.finditer(
        r'<form[^>]+id=["\']bulkForm["\']', content)]
    print(f"\n  <form id='bulkForm'> occurrences: {len(bulk_forms)}")
    for pos, match in bulk_forms:
        ln = content[:pos].count('\n') + 1
        print(f"    Line {ln}: {match[:120]}")

    # Check for form.reset() in bulk edit context
    resets = [(m.start(), m.group()) for m in re.finditer(r'form\.reset\(\)', content)]
    print(f"\n  form.reset() calls: {len(resets)}")
    for pos, match in resets:
        ln = content[:pos].count('\n') + 1
        context = content[max(0,pos-100):pos+100].replace('\r','').replace('\n',' ')
        print(f"    Line {ln}: ...{context}...")

    # Check how selected_ids are injected into the form for submission
    sid_injects = [(m.start(), m.group()) for m in re.finditer(
        r'(bulk_selected_ids|selected_ids).{0,5}value\s*=', content)]
    print(f"\n  selected_ids value assignments (form injection): {len(sid_injects)}")
    for pos, match in sid_injects:
        ln = content[:pos].count('\n') + 1
        snippet = content[pos:pos+100].replace('\r','').replace('\n',' ')
        print(f"    Line {ln}: {snippet[:100]}")

files = [
    ('templates/admin_subjects.html', 'SUBJECTS'),
    ('templates/admin_teachers.html', 'TEACHERS'),
    ('templates/admin_classrooms.html', 'CLASSROOMS'),
    ('templates/admin_sections.html', 'SECTIONS'),
]

for fpath, mname in files:
    try:
        analyze_js(fpath, mname)
    except Exception as e:
        print(f"ERROR analyzing {fpath}: {e}")

print("\n\nANALYSIS COMPLETE")
