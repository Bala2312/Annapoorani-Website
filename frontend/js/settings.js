document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#settingsStatus');
  const operationalSettings = document.querySelector('#operationalSettings');
  const roleTable = document.querySelector('#roleSummary');
  const pendingOwnerInputs = document.querySelector('#pendingOwnerInputs');
  const contactEnquiries = document.querySelector('#contactEnquiries');
  const editableSettingsForm = document.querySelector('#editableSettingsForm');
  const adminProvisioningCard = document.querySelector('#adminProvisioningCard');
  const adminProvisionForm = document.querySelector('#adminProvisionForm');
  const adminProvisionStatus = document.querySelector('#adminProvisionStatus');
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

    const saved = config.saved || {};
    document.querySelector('#settingTimezone').value = saved.timezone || config.service_day?.timezone || 'Asia/Kolkata';
    document.querySelector('#settingCutoff').value = saved.cutoff || config.service_day?.cutoff || '00:00';
    document.querySelector('#settingPhone').value = saved.business_phone || config.business_contact?.phone || '';
    document.querySelector('#settingEmail').value = saved.business_email || config.business_contact?.email || '';
    document.querySelector('#settingPaymentMode').value = saved.payment_mode || config.ordering?.payment_mode || 'unconfigured';
    document.querySelector('#settingConfirmationMode').value = saved.order_confirmation_mode || config.ordering?.confirmation_mode || 'unconfigured';
    document.querySelector('#settingDomain').value = saved.domain || '';
    document.querySelector('#settingRegion').value = saved.hosting_region || '';
    document.querySelector('#settingExpenses').value = (saved.expense_categories || config.expense_categories || []).join(', ');
    document.querySelector('#settingPublicOrdering').checked = Boolean(saved.public_ordering_enabled ?? config.ordering?.enabled);

    editableSettingsForm?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const payload = {
        timezone: document.querySelector('#settingTimezone').value.trim(),
        cutoff: document.querySelector('#settingCutoff').value,
        business_phone: document.querySelector('#settingPhone').value.trim(),
        business_email: document.querySelector('#settingEmail').value.trim(),
        payment_mode: document.querySelector('#settingPaymentMode').value,
        order_confirmation_mode: document.querySelector('#settingConfirmationMode').value,
        domain: document.querySelector('#settingDomain').value.trim(),
        hosting_region: document.querySelector('#settingRegion').value.trim(),
        expense_categories: document.querySelector('#settingExpenses').value.split(',').map((item) => item.trim()).filter(Boolean),
        public_ordering_enabled: document.querySelector('#settingPublicOrdering').checked,
      };
      try {
        await window.api.apiRequest('/settings/operational', { method: 'PUT', body: JSON.stringify(payload) });
        setStatus('Settings saved.', 'success');
      } catch (error) {
        setStatus(window.ui.sanitizeUserError(error, 'Unable to save settings.'), 'danger');
      }
    });

    let user = {};
    try {
      user = JSON.parse(localStorage.getItem('ck_user') || '{}');
    } catch (error) {
      console.warn('[Settings] Stored user profile is invalid', error);
    }
    const role = String(user.role || '').toLowerCase();
    if (stockMasterLink && !['admin', 'manager'].includes(role)) {
      stockMasterLink.style.display = 'none';
    }
    if (adminProvisioningCard && role !== 'admin') {
      adminProvisioningCard.style.display = 'none';
    }

    setStatus('Operational settings loaded from the server. Changes require an authorized configuration update.', 'success');
  } catch (error) {
    console.error('[Settings] Unable to load operational configuration', error);
    setStatus(window.ui.sanitizeUserError(error, 'Unable to load operational settings.'), 'danger');
  }

  if (contactEnquiries) {
    try {
      const response = await window.api.apiRequest('/contact');
      const enquiries = response.enquiries || [];
      contactEnquiries.innerHTML = enquiries.length
        ? enquiries.map((row) => `
          <tr>
            <td>${escapeHtml(row.id)}</td>
            <td>${escapeHtml(row.name)}</td>
            <td>${escapeHtml(row.email)}<br>${escapeHtml(row.phone)}</td>
            <td><strong>${escapeHtml(row.request_type)}</strong><br>${escapeHtml(row.message)}</td>
            <td>${escapeHtml(row.status)}</td>
            <td>${row.status === 'reviewed'
              ? 'Reviewed'
              : `<button type="button" class="btn btn-sm btn-outline-primary" data-review-enquiry="${Number(row.id)}">Mark reviewed</button>`}</td>
          </tr>
        `).join('')
        : '<tr><td colspan="6">No contact enquiries.</td></tr>';
      contactEnquiries.querySelectorAll('[data-review-enquiry]').forEach((button) => {
        button.addEventListener('click', async () => {
          button.disabled = true;
          try {
            await window.api.apiRequest(`/contact/${encodeURIComponent(button.dataset.reviewEnquiry)}/review`, { method: 'POST' });
            window.location.reload();
          } catch (error) {
            button.disabled = false;
            window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to review enquiry.'), 'error');
          }
        });
      });
    } catch (error) {
      contactEnquiries.innerHTML = `<tr><td colspan="6">${escapeHtml(window.ui.sanitizeUserError(error, 'Unable to load enquiries.'))}</td></tr>`;
    }
  }

  if (adminProvisionForm) {
    const setProvisionStatus = (message, variant) => {
      adminProvisionStatus.textContent = message;
      adminProvisionStatus.className = `alert alert-${variant}`;
    };
    document.querySelector('#requestAdminOtp').addEventListener('click', async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      try {
        const result = await window.api.apiRequest('/auth/admin/request-otp', { method: 'POST' });
        setProvisionStatus(
          `Official verification sent via ${result.channels.join(' and ')}. Check ${result.email}${result.phone ? ` or ${result.phone}` : ''}.`,
          'success',
        );
      } catch (error) {
        setProvisionStatus(window.ui.sanitizeUserError(error, 'Unable to send official verification.'), 'danger');
      } finally {
        button.disabled = false;
      }
    });
    adminProvisionForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const payload = {
        username: document.querySelector('#provisionUsername').value.trim(),
        full_name: document.querySelector('#provisionName').value.trim(),
        mobile_number: document.querySelector('#provisionMobile').value.trim(),
        email: document.querySelector('#provisionEmail').value.trim(),
        password: document.querySelector('#provisionPassword').value,
        role: document.querySelector('#provisionRole').value,
        email_otp: document.querySelector('#provisionEmailOtp').value.trim(),
        sms_otp: document.querySelector('#provisionSmsOtp').value.trim() || null,
      };
      const submit = adminProvisionForm.querySelector('button[type="submit"]');
      submit.disabled = true;
      try {
        const result = await window.api.apiRequest('/auth/admin/provision', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        adminProvisionForm.reset();
        setProvisionStatus(`Account ${result.user.username} created with role ${result.user.role}.`, 'success');
      } catch (error) {
        setProvisionStatus(window.ui.sanitizeUserError(error, 'Unable to provision account.'), 'danger');
      } finally {
        submit.disabled = false;
      }
    });
  }
});
