document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#contactEnquiryForm');
  const status = document.querySelector('#contactEnquiryStatus');
  if (!form) return;

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = form.querySelector('button[type="submit"]');
    const setStatus = (message, variant) => {
      status.textContent = message;
      status.className = `alert alert-${variant}`;
    };
    const payload = {
      name: document.querySelector('#name').value.trim(),
      email: document.querySelector('#email').value.trim(),
      phone: document.querySelector('#phone').value.trim(),
      request_type: document.querySelector('#service').value,
      message: document.querySelector('#message').value.trim(),
      website_url: document.querySelector('#website_url').value,
    };
    if (payload.name.length < 2 || payload.phone.length < 8 || payload.message.length < 10) {
      setStatus('Complete all fields with a valid name, phone number, and message.', 'warning');
      return;
    }
    button.disabled = true;
    button.textContent = 'Sending…';
    try {
      const result = await window.api.apiRequest('/contact', { method: 'POST', body: JSON.stringify(payload) });
      form.reset();
      setStatus(`Thank you. Your enquiry was received and is under review (reference ${result.enquiry_id}).`, 'success');
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to submit your enquiry.'), 'danger');
    } finally {
      button.disabled = false;
      button.textContent = 'Send enquiry';
    }
  });
});
