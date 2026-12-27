document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#profileStatus');
  let profileData = null;

  function setStatus(message, variant = 'info') {
    status.textContent = message;
    status.className = `alert alert-${variant}`;
  }

  async function loadProfile() {
    try {
      profileData = await window.api.apiRequest('/customer/profile');
      const profile = profileData.profile || {};
      document.querySelector('#profileName').value = profile.name || '';
      document.querySelector('#profileAge').value = profile.age || '';
      document.querySelector('#profileSex').value = profile.sex || '';
      document.querySelector('#profilePhone').value = profile.phone || '';
      document.querySelector('#profileEmail').value = profile.email || '';
      document.querySelector('#profileFavorites').value = (profile.favorite_dishes || []).join(', ');
      document.querySelector('#profileDiet').value = profile.dietary_preferences || '';
      document.querySelector('#profileAllergy').value = profile.allergy_notes || '';
      document.querySelector('#profileCommunication').value = profile.communication_preferences || '';
      document.querySelector('#orderEmailNotifications').checked = profile.order_email_notifications !== false;
      document.querySelector('#orderSmsNotifications').checked = profile.order_sms_notifications !== false;
      renderAddresses(profileData.addresses || []);
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to load profile.'), 'danger');
    }
  }

  function renderAddresses(addresses) {
    const root = document.querySelector('#savedAddresses');
    root.innerHTML = addresses.length ? addresses.map((address) => `
      <article class="border rounded p-3 mb-2">
        <div class="d-flex justify-content-between gap-2">
          <div>
            <strong>${window.ui.escapeHtml(address.label)}${address.is_default ? ' · Default' : ''}</strong>
            <div>${window.ui.escapeHtml(address.house_flat)}, ${window.ui.escapeHtml(address.street)}, ${window.ui.escapeHtml(address.area)}</div>
            <div>${window.ui.escapeHtml(address.city)} - ${window.ui.escapeHtml(address.pin_code)}</div>
            ${address.landmark ? `<small class="text-muted">Landmark: ${window.ui.escapeHtml(address.landmark)}</small>` : ''}
            ${address.delivery_instructions ? `<div class="small">${window.ui.escapeHtml(address.delivery_instructions)}</div>` : ''}
          </div>
          <div class="d-flex flex-column gap-2">
            <button type="button" class="btn btn-sm btn-outline-primary" data-edit-address="${address.id}">Edit</button>
            <button type="button" class="btn btn-sm btn-outline-danger" data-delete-address="${address.id}">Delete</button>
          </div>
        </div>
      </article>
    `).join('') : '<p class="text-muted mb-0">No saved addresses.</p>';

    root.querySelectorAll('[data-edit-address]').forEach((button) => {
      button.addEventListener('click', () => {
        const address = addresses.find((item) => item.id === Number(button.dataset.editAddress));
        if (!address) return;
        document.querySelector('#addressId').value = address.id;
        document.querySelector('#addressLabel').value = address.label;
        document.querySelector('#houseFlat').value = address.house_flat;
        document.querySelector('#street').value = address.street;
        document.querySelector('#area').value = address.area;
        document.querySelector('#city').value = address.city;
        document.querySelector('#pinCode').value = address.pin_code;
        document.querySelector('#landmark').value = address.landmark || '';
        document.querySelector('#deliveryInstructions').value = address.delivery_instructions || '';
        document.querySelector('#addressDefault').checked = address.is_default;
      });
    });
    root.querySelectorAll('[data-delete-address]').forEach((button) => {
      button.addEventListener('click', async () => {
        if (!confirm('Delete this saved address?')) return;
        await window.api.apiRequest(`/customer/addresses/${encodeURIComponent(button.dataset.deleteAddress)}`, { method: 'DELETE' });
        await loadProfile();
      });
    });
  }

  document.querySelector('#profileForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      await window.api.apiRequest('/customer/profile', {
        method: 'PUT',
        body: JSON.stringify({
          full_name: document.querySelector('#profileName').value.trim(),
          age: document.querySelector('#profileAge').value ? Number(document.querySelector('#profileAge').value) : null,
          sex: document.querySelector('#profileSex').value,
          favorite_dishes: document.querySelector('#profileFavorites').value.split(',').map((value) => value.trim()).filter(Boolean),
          dietary_preferences: document.querySelector('#profileDiet').value.trim(),
          allergy_notes: document.querySelector('#profileAllergy').value.trim(),
          communication_preferences: document.querySelector('#profileCommunication').value.trim(),
          order_email_notifications: document.querySelector('#orderEmailNotifications').checked,
          order_sms_notifications: document.querySelector('#orderSmsNotifications').checked,
        }),
      });
      setStatus('Profile saved.', 'success');
      await loadProfile();
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to save profile.'), 'danger');
    }
  });

  document.querySelector('#addressForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      await window.api.apiRequest('/customer/addresses', {
        method: 'PUT',
        body: JSON.stringify({
          id: document.querySelector('#addressId').value ? Number(document.querySelector('#addressId').value) : null,
          label: document.querySelector('#addressLabel').value.trim(),
          house_flat: document.querySelector('#houseFlat').value.trim(),
          street: document.querySelector('#street').value.trim(),
          area: document.querySelector('#area').value.trim(),
          city: document.querySelector('#city').value.trim(),
          pin_code: document.querySelector('#pinCode').value.trim(),
          landmark: document.querySelector('#landmark').value.trim(),
          delivery_instructions: document.querySelector('#deliveryInstructions').value.trim(),
          is_default: document.querySelector('#addressDefault').checked,
        }),
      });
      setStatus('Address saved.', 'success');
      document.querySelector('#addressForm').reset();
      document.querySelector('#addressId').value = ''; // reset() keeps hidden fields; the next save must add, not overwrite
      document.querySelector('#addressLabel').value = 'Home';
      await loadProfile();
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to save address.'), 'danger');
    }
  });

  document.querySelector('#clearAddressForm').addEventListener('click', () => {
    document.querySelector('#addressForm').reset();
    document.querySelector('#addressId').value = '';
    document.querySelector('#addressLabel').value = 'Home';
  });

  document.querySelector('#passwordChangeForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      await window.api.apiRequest('/customer/account/password', {
        method: 'POST',
        body: JSON.stringify({
          current_password: document.querySelector('#currentPassword').value,
          new_password: document.querySelector('#newPassword').value,
        }),
      });
      setStatus('Password changed. Sign in again with your new password.', 'success');
      localStorage.removeItem('ck_user');
      window.setTimeout(() => { window.location.href = '/pages/login.html'; }, 1200);
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to change password.'), 'danger');
    }
  });

  document.querySelector('#sendEmailCode').addEventListener('click', async () => {
    try {
      const email = document.querySelector('#newEmail').value.trim();
      const result = await window.api.apiRequest('/customer/account/email/request', {
        method: 'POST',
        body: JSON.stringify({ email }),
      });
      setStatus(result.message || 'Email verification code sent.', 'success');
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to send email verification code.'), 'danger');
    }
  });

  document.querySelector('#emailChangeForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      const email = document.querySelector('#newEmail').value.trim();
      await window.api.apiRequest('/customer/account/email/confirm', {
        method: 'POST',
        body: JSON.stringify({ email, otp: document.querySelector('#emailCode').value.trim() }),
      });
      setStatus('Email verified and updated.', 'success');
      document.querySelector('#emailCode').value = '';
      await loadProfile();
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to verify the new email.'), 'danger');
    }
  });

  document.querySelector('#sendPhoneCode').addEventListener('click', async () => {
    try {
      const phone = document.querySelector('#newPhone').value.trim();
      const result = await window.api.apiRequest('/customer/account/phone/request', {
        method: 'POST',
        body: JSON.stringify({ phone }),
      });
      setStatus(result.message || 'SMS verification code sent.', 'success');
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to send SMS verification code.'), 'danger');
    }
  });

  document.querySelector('#phoneChangeForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      const phone = document.querySelector('#newPhone').value.trim();
      await window.api.apiRequest('/customer/account/phone/confirm', {
        method: 'POST',
        body: JSON.stringify({ phone, otp: document.querySelector('#phoneCode').value.trim() }),
      });
      setStatus('Phone verified and updated.', 'success');
      document.querySelector('#phoneCode').value = '';
      await loadProfile();
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to verify the new phone.'), 'danger');
    }
  });

  document.querySelector('#exportAccountData').addEventListener('click', async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const data = await window.api.apiRequest('/customer/account/export');
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `annapoorani-account-export-${new Date().toISOString().slice(0, 10)}.json`;
      link.click();
      URL.revokeObjectURL(url);
      setStatus('Your account data export has been downloaded.', 'success');
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to export account data.'), 'danger');
    } finally {
      button.disabled = false;
    }
  });

  document.querySelector('#deleteAccountForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!confirm('Permanently remove your customer profile and support tickets?')) return;
    try {
      await window.api.apiRequest('/customer/account', {
        method: 'DELETE',
        body: JSON.stringify({
          current_password: document.querySelector('#deletePassword').value,
          confirmation: document.querySelector('#deleteConfirmation').value,
        }),
      });
      localStorage.removeItem('ck_user');
      alert('Your account has been deleted.');
      window.location.href = '/pages/login.html';
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to delete your account.'), 'danger');
    }
  });

  await loadProfile();
});
