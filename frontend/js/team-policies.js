// "Policies for your role" panel on the kitchen dashboard.
document.addEventListener('DOMContentLoaded', async () => {
  const root = document.querySelector('#teamPolicies');
  if (!root) return;
  const labels = { staff: 'Staff', manager: 'Managers', admin: 'Admins', all: 'Everyone' };
  try {
    const data = await window.api.apiRequest('/policies/team');
    const policies = data.policies || [];
    root.innerHTML = policies.length
      ? policies.map((policy) => `
        <details class="team-policy border rounded p-3 mb-2">
          <summary><strong>${window.ui.escapeHtml(policy.title)}</strong>
            <span class="badge rounded-pill text-bg-light border ms-2">${window.ui.escapeHtml(labels[policy.audience] || policy.audience)}</span></summary>
          ${policy.content_type === 'pdf' && policy.file_path
            ? `<a class="btn btn-sm btn-outline-primary mt-2" href="${window.ui.escapeHtml(policy.file_path)}" target="_blank" rel="noopener">Open PDF</a>`
            : `<div class="mt-2" style="white-space:pre-wrap;">${window.ui.escapeHtml(policy.text_content)}</div>`}
        </details>
      `).join('')
      : '<p class="text-muted mb-0">No team policies have been published for your role yet.</p>';
  } catch (error) {
    root.innerHTML = '<p class="text-muted mb-0">Team policies are unavailable right now.</p>';
  }
});
