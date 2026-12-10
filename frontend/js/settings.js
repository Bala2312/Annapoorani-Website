document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#settingsStatus');
  const operationalSettings = document.querySelector('#operationalSettings');
  const roleTable = document.querySelector('#roleSummary');
  const pendingOwnerInputs = document.querySelector('#pendingOwnerInputs');
  const stockMasterLink = document.querySelector('#stockMasterLink');

  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  })[character]);
  const setStatus = (message, variant = 'info') => {
    status.textContent = message;
    status.className = `alert alert-${variant}`;
  };
  const displayValue = (value) => value === null || value === undefined || value === ''
    ? 'Not configured'
    : String(value);

  try {
    const config = await window.api.apiRequest('/settings/operational');
    const rows = [
      ['Application environment', config.environment],
      ['Service-day timezone', config.service_day?.timezone],
      ['Service-day cutoff', config.service_day?.cutoff],
      ['Business phone', config.business_contact?.phone],
      ['Business email', config.business_contact?.email],
      ['Public ordering', config.ordering?.enabled ? 'Enabled' : 'Disabled'],
      ['Order confirmation', config.ordering?.confirmation_mode],
      ['Payment collection', config.ordering?.payment_mode],
      ['Currency', config.ordering?.currency],
      ['SMS', `${config.integrations?.sms?.provider || 'Not selected'} (${config.integrations?.sms?.configured ? 'configured' : 'not configured'})`],
      ['Market-price source', `${config.integrations?.market_prices?.source || 'Not selected'} (${config.integrations?.market_prices?.configured ? 'configured' : 'not configured'})`],
      ['Monitoring', config.integrations?.monitoring?.active ? 'Active' : config.integrations?.monitoring?.configured ? 'Configured, not active' : 'Not configured'],
      ['Staff registration', config.staff_registration_enabled ? 'Enabled' : 'Disabled'],
      ['Expense categories', config.expense_categories?.length ? config.expense_categories.join(', ') : 'Not configured'],
      ['Operational policies', config.pending_policy_keys?.length ? `Pending: ${config.pending_policy_keys.join(', ')}` : 'Configured']
    ];

    operationalSettings.innerHTML = rows.map(([label, value]) => `
      <div class="d-flex justify-content-between gap-3 border-bottom py-2">
        <dt class="mb-0">${escapeHtml(label)}</dt>
        <dd class="mb-0 text-end">${escapeHtml(displayValue(value))}</dd>
      </div>
    `).join('');

    const roles = Object.entries(config.role_permissions || {});
    roleTable.innerHTML = roles.length
      ? roles.map(([role, permissions]) => `
        <tr>
          <td>${escapeHtml(role)}</td>
          <td>${escapeHtml(Array.isArray(permissions) && permissions.length ? permissions.join(', ') : 'No permissions configured')}</td>
        </tr>
      `).join('')
      : '<tr><td colspan="2">No role permissions are configured.</td></tr>';

    const pending = config.pending_owner_inputs || [];
    pendingOwnerInputs.innerHTML = pending.length
      ? pending.map((item) => `<li>${escapeHtml(item)}</li>`).join('')
      : '<li>No pending owner inputs.</li>';

    let user = {};
    try {
      user = JSON.parse(localStorage.getItem('ck_user') || '{}');
    } catch (error) {
      console.warn('[Settings] Stored user profile is invalid', error);
    }
    if (stockMasterLink && String(user.role || '').toLowerCase() !== 'admin') {
      stockMasterLink.style.display = 'none';
    }

    setStatus('Operational settings loaded from the server. Changes require an authorized configuration update.', 'success');
  } catch (error) {
    console.error('[Settings] Unable to load operational configuration', error);
    setStatus(window.ui.sanitizeUserError(error, 'Unable to load operational settings.'), 'danger');
  }
});
