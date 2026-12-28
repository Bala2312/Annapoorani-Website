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
  const adminMfaCard = document.querySelector('#adminMfaCard');
  const outboxCard = document.querySelector('#orderNotificationOutboxCard');
  let currentUserRole = '';
  try {
    currentUserRole = String(JSON.parse(localStorage.getItem('ck_user') || '{}').role || '').toLowerCase();
  } catch (error) {
    console.warn('[Settings] Stored user profile is invalid', error);
  }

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
    const kitchenAddress = document.querySelector('#settingKitchenAddress');
    if (kitchenAddress) kitchenAddress.value = saved.kitchen_address || '';
    const upiId = document.querySelector('#settingUpiId');
    if (upiId) upiId.value = saved.upi_id || 'anulavanya2026@oksbi';
    const upiPayee = document.querySelector('#settingUpiPayee');
    if (upiPayee) upiPayee.value = saved.upi_payee_name || 'Sri Annapoorani Veg Delight';
    const whatsappNumber = document.querySelector('#settingWhatsappNumber');
    if (whatsappNumber) whatsappNumber.value = saved.whatsapp_order_number || '+91 82488 65750';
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
        kitchen_address: (document.querySelector('#settingKitchenAddress')?.value || '').trim(),
        upi_id: (document.querySelector('#settingUpiId')?.value || '').trim(),
        upi_payee_name: (document.querySelector('#settingUpiPayee')?.value || '').trim(),
        whatsapp_order_number: (document.querySelector('#settingWhatsappNumber')?.value || '').trim(),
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
    currentUserRole = role;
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

  if (currentUserRole !== 'admin') {
    if (adminMfaCard) adminMfaCard.style.display = 'none';
    if (outboxCard) outboxCard.style.display = 'none';
    return;
  }

  const mfaStatus = document.querySelector('#adminMfaStatus');
  const mfaSetup = document.querySelector('#adminMfaSetup');
  const mfaStartForm = document.querySelector('#adminMfaStartForm');
  const mfaConfirmForm = document.querySelector('#adminMfaConfirmForm');
  const mfaDisableForm = document.querySelector('#adminMfaDisableForm');
  const recoveryCodes = document.querySelector('#adminMfaRecoveryCodes');
  let mfaRequired = true;

  try {
    const result = await window.api.apiRequest('/auth/admin/mfa/status');
    mfaRequired = Boolean(result.required);
    if (result.enabled) {
      mfaStatus.textContent = mfaRequired
        ? 'MFA is enabled and required for every administrator sign-in.'
        : 'MFA is enabled for your administrator account.';
      mfaStartForm.classList.add('d-none');
      mfaDisableForm.classList.toggle('d-none', mfaRequired);
    } else {
      mfaStatus.textContent = result.required
        ? 'MFA enrollment is required before administrator access can continue.'
        : 'MFA is not enabled for this administrator account.';
      mfaStartForm.classList.remove('d-none');
      mfaDisableForm.classList.add('d-none');
    }
  } catch (error) {
    mfaStatus.textContent = window.ui.sanitizeUserError(error, 'Unable to load administrator MFA status.');
  }

  mfaStartForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submit = mfaStartForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      const result = await window.api.apiRequest('/auth/admin/mfa/setup', {
        method: 'POST',
        body: JSON.stringify({ current_password: document.querySelector('#adminMfaPassword').value }),
      });
      document.querySelector('#adminMfaSecret').textContent = result.secret;
      document.querySelector('#adminMfaUri').textContent = result.otpauth_uri;
      mfaSetup.classList.remove('d-none');
      mfaStatus.textContent = 'Scan or enter the secret in your authenticator app, then verify a current code.';
    } catch (error) {
      mfaStatus.textContent = window.ui.sanitizeUserError(error, 'Unable to start MFA enrollment.');
    } finally {
      submit.disabled = false;
    }
  });

  mfaConfirmForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submit = mfaConfirmForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      const result = await window.api.apiRequest('/auth/admin/mfa/confirm', {
        method: 'POST',
        body: JSON.stringify({ code: document.querySelector('#adminMfaConfirmCode').value.trim() }),
      });
      recoveryCodes.textContent = `Save these one-time recovery codes now. They will not be shown again: ${result.recovery_codes.join(' · ')}`;
      recoveryCodes.classList.remove('d-none');
      mfaStatus.textContent = 'Administrator MFA enabled.';
      mfaSetup.classList.add('d-none');
      mfaStartForm.classList.add('d-none');
      mfaDisableForm.classList.toggle('d-none', mfaRequired);
      mfaConfirmForm.reset();
    } catch (error) {
      mfaStatus.textContent = window.ui.sanitizeUserError(error, 'Unable to confirm MFA enrollment.');
    } finally {
      submit.disabled = false;
    }
  });

  mfaDisableForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!confirm('Disable administrator MFA for this account?')) return;
    const submit = mfaDisableForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      await window.api.apiRequest('/auth/admin/mfa/disable', {
        method: 'POST',
        body: JSON.stringify({
          current_password: document.querySelector('#adminMfaDisablePassword').value,
          code: document.querySelector('#adminMfaDisableCode').value.trim(),
        }),
      });
      mfaStatus.textContent = 'Administrator MFA disabled.';
      mfaDisableForm.classList.add('d-none');
      mfaStartForm.classList.remove('d-none');
      mfaDisableForm.reset();
      recoveryCodes.classList.add('d-none');
    } catch (error) {
      mfaStatus.textContent = window.ui.sanitizeUserError(error, 'Unable to disable MFA.');
    } finally {
      submit.disabled = false;
    }
  });

  const outboxStatus = document.querySelector('#orderOutboxStatus');
  const outboxRows = document.querySelector('#orderOutboxRows');
  const outboxFilter = document.querySelector('#outboxStatusFilter');
  let outboxPage = 1;
  const outboxPageSize = 20;
  let outboxPages = 1;

  async function loadOrderOutbox() {
    const params = new URLSearchParams({ page: String(outboxPage), page_size: String(outboxPageSize) });
    if (outboxFilter.value) params.set('status', outboxFilter.value);
    outboxStatus.textContent = '';
    outboxStatus.className = 'alert alert-info d-none mt-3';
    try {
      const result = await window.api.apiRequest(`/notifications/order-outbox?${params.toString()}`);
      const rows = result.notifications || [];
      outboxPages = Math.max(1, Math.ceil((result.total || 0) / outboxPageSize));
      document.querySelector('#orderOutboxPage').textContent = `Page ${outboxPage} of ${outboxPages} · ${result.total || 0} messages`;
      document.querySelector('#orderOutboxPrevious').disabled = outboxPage <= 1;
      document.querySelector('#orderOutboxNext').disabled = outboxPage >= outboxPages;
      outboxRows.innerHTML = rows.length ? rows.map((row) => `
        <tr>
          <td><a href="/pages/orders.html">#${escapeHtml(row.order_id)}</a></td>
          <td>${escapeHtml(row.channel)}<br><small class="text-muted">${escapeHtml(row.recipient)}</small></td>
          <td><strong>${escapeHtml(row.subject || 'Order update')}</strong><br><small>${escapeHtml(row.body_preview)}</small></td>
          <td>${escapeHtml(row.status)}</td>
          <td>${escapeHtml(row.attempts)}</td>
          <td>${escapeHtml(row.last_error || '—')}</td>
          <td>${row.status === 'failed'
            ? `<button type="button" class="btn btn-sm btn-outline-primary" data-retry-outbox="${Number(row.id)}">Retry</button>`
            : '—'}</td>
        </tr>
      `).join('') : '<tr><td colspan="7" class="text-muted">No order notifications found.</td></tr>';
      outboxRows.querySelectorAll('[data-retry-outbox]').forEach((button) => {
        button.addEventListener('click', async () => {
          button.disabled = true;
          try {
            await window.api.apiRequest(`/notifications/order-outbox/${encodeURIComponent(button.dataset.retryOutbox)}/retry`, { method: 'POST' });
            outboxStatus.textContent = 'Notification requeued. The background worker will retry delivery.';
            outboxStatus.className = 'alert alert-success mt-3';
            await loadOrderOutbox();
          } catch (error) {
            button.disabled = false;
            outboxStatus.textContent = window.ui.sanitizeUserError(error, 'Unable to retry notification.');
            outboxStatus.className = 'alert alert-danger mt-3';
          }
        });
      });
    } catch (error) {
      outboxRows.innerHTML = `<tr><td colspan="7">${escapeHtml(window.ui.sanitizeUserError(error, 'Unable to load order notifications.'))}</td></tr>`;
      outboxStatus.textContent = 'Order notification history could not be loaded.';
      outboxStatus.className = 'alert alert-danger mt-3';
    }
  }

  document.querySelector('#refreshOrderOutbox').addEventListener('click', loadOrderOutbox);
  outboxFilter.addEventListener('change', () => {
    outboxPage = 1;
    loadOrderOutbox();
  });
  document.querySelector('#orderOutboxPrevious').addEventListener('click', () => {
    outboxPage = Math.max(1, outboxPage - 1);
    loadOrderOutbox();
  });
  document.querySelector('#orderOutboxNext').addEventListener('click', () => {
    outboxPage = Math.min(outboxPages, outboxPage + 1);
    loadOrderOutbox();
  });
  await loadOrderOutbox();
});
