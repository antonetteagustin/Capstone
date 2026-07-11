import os
import glob
import re

# 1. Update confirmBulkEdit in all HTML files
js_code = """function confirmBulkEdit() {
    const form = document.getElementById('bulkForm');
    const formData = new FormData(form);
    const scrollPos = window.scrollY;
    
    // UI Feedback
    const submitBtn = document.querySelector('#bulkEditModal .btn-primary');
    const origText = submitBtn ? submitBtn.innerHTML : 'Save Changes';
    if(submitBtn) { submitBtn.innerHTML = 'Saving...'; submitBtn.disabled = true; }

    fetch(form.action, {
        method: 'POST',
        body: formData,
        headers: { 'X-Requested-With': 'XMLHttpRequest' }
    })
    .then(response => response.text())
    .then(html => {
        const parser = new DOMParser();
        const doc = parser.parseFromString(html, 'text/html');
        
        const newForm = doc.getElementById('bulkForm');
        if (newForm) {
            document.getElementById('bulkForm').innerHTML = newForm.innerHTML;
        }
        
        closeBulkEditModal();
        if(submitBtn) { submitBtn.innerHTML = origText; submitBtn.disabled = false; }
        
        window.scrollTo(0, scrollPos);
        
        if (typeof lucide !== 'undefined') lucide.createIcons();
        if (typeof syncAndFilter === 'function') syncAndFilter();
        if (typeof updateBulkButton === 'function') updateBulkButton();
        if (typeof showToast === 'function') showToast('Bulk update successful!');
    })
    .catch(err => {
        console.error(err);
        if(submitBtn) { submitBtn.innerHTML = origText; submitBtn.disabled = false; }
        if (typeof showToast === 'function') showToast('Error saving updates.', 'error');
    });
}"""

for file_path in glob.glob('templates/*.html'):
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    if 'function confirmBulkEdit()' in content:
        # replace the function
        content = re.sub(
            r'function confirmBulkEdit\(\)\s*\{\s*document\.getElementById\(\'bulkForm\'\)\.submit\(\);\s*\}',
            js_code,
            content,
            flags=re.MULTILINE
        )
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)

# 2. Update schedule update / location.reload() in admin_setup.html
setup_path = 'templates/admin_setup.html'
with open(setup_path, 'r', encoding='utf-8') as f:
    content = f.read()

setup_js_refresh = """else {
                                    // Partial UI refresh instead of full reload
                                    fetch(window.location.href)
                                    .then(r => r.text())
                                    .then(html => {
                                        const parser = new DOMParser();
                                        const doc = parser.parseFromString(html, 'text/html');
                                        
                                        // Update specific components
                                        const currentSchedules = doc.querySelector('.dashboard-grid');
                                        if (currentSchedules && document.querySelector('.dashboard-grid')) {
                                            document.querySelector('.dashboard-grid').innerHTML = currentSchedules.innerHTML;
                                        }
                                        
                                        if (typeof lucide !== 'undefined') lucide.createIcons();
                                    });
                                }"""

content = content.replace("else location.reload();", setup_js_refresh)

with open(setup_path, 'w', encoding='utf-8') as f:
    f.write(content)
