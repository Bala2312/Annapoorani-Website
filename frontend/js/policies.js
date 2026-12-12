document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#policyStatus');
  const form = document.querySelector('#policyForm');
  const slugInput = document.querySelector('#policySlug');
  const titleInput = document.querySelector('#policyTitle');
  const textInput = document.querySelector('#policyText');
  const publishedInput = document.querySelector('#policyPublished');
  const list = document.querySelector('#policyList');

  const setStatus = (message, variant = 'info') => {
    status.textContent = message;
    status.className = `alert alert-${variant}`;
  };
  const load = async () => {
    try {
      const data = await window.api.apiRequest('/policies/admin');
      const rows = data.policies || [];
      list.innerHTML = rows.length ? rows.map((row) => `
        <div class="border rounded p-3 mb-2">
          <strong>${window.ui.escapeHtml(row.title)}</strong>
          <div class="small text-muted">${window.ui.escapeHtml(row.slug)} · ${row.is_published ? 'Published' : 'Draft'} · ${window.ui.escapeHtml(row.content_type)}</div>
          ${row.file_path ? `<a href="${window.ui.escapeHtml(row.file_path)}" target="_blank" rel="noopener">View PDF: ${window.ui.escapeHtml(row.file_name || 'policy.pdf')}</a>` : ''}
        </div>
      `).join('') : '<p class="text-muted mb-0">No policies have been saved.</p>';
      const bySlug = Object.fromEntries(rows.map((row) => [row.slug, row]));
      slugInput.addEventListener('change', () => {
        const row = bySlug[slugInput.value];
        titleInput.value = row?.title || slugInput.value.replace(/-/g, ' ').replace(/\b\w/g, (char) => char.toUpperCase());
        textInput.value = row?.text_content || '';
        publishedInput.checked = row?.is_published !== false;
      }, { once: false });
      slugInput.dispatchEvent(new Event('change'));
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to load policies.'), 'danger');
    }
  };

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      await window.api.apiRequest(`/policies/${encodeURIComponent(slugInput.value)}`, {
        method: 'PUT',
        body: JSON.stringify({
          title: titleInput.value.trim(),
          text_content: textInput.value,
          is_published: publishedInput.checked,
        }),
      });
      setStatus('Policy saved.', 'success');
      await load();
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to save policy.'), 'danger');
    }
  });

  document.querySelector('#policyPdfUpload').addEventListener('click', async () => {
    const file = document.querySelector('#policyPdf').files[0];
    if (!file) {
      setStatus('Select a PDF policy file first.', 'warning');
      return;
    }
    const formData = new FormData();
    formData.append('file', file);
    try {
      await window.api.apiRequest(`/policies/${encodeURIComponent(slugInput.value)}/pdf`, {
        method: 'POST',
        body: formData,
      });
      setStatus('Policy PDF uploaded.', 'success');
      await load();
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to upload policy PDF.'), 'danger');
    }
  });

  await load();
});
