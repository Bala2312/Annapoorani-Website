document.addEventListener('DOMContentLoaded', async () => {
  const root = document.querySelector('#publicPolicies');
  try {
    const data = await window.api.apiRequest('/policies');
    root.innerHTML = (data.policies || []).length
      ? data.policies.map((policy) => `
        <article class="form-card mb-3">
          <h2 style="font-size:1.35rem;">${window.ui.escapeHtml(policy.title)}</h2>
          ${policy.content_type === 'pdf' && policy.file_path
            ? `<a class="btn btn-outline-primary" href="${window.ui.escapeHtml(policy.file_path)}" target="_blank" rel="noopener">View PDF</a>`
            : `<div style="white-space:pre-wrap;">${window.ui.escapeHtml(policy.text_content)}</div>`}
        </article>
      `).join('')
      : '<p class="text-muted">No published policies are available.</p>';
  } catch (error) {
    root.innerHTML = '<p class="text-danger">Policies are temporarily unavailable.</p>';
  }
});
