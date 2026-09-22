document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#loginForm');
  const statusEl = document.querySelector('#loginStatus');
  const usernameInput = document.querySelector('#usernameInput');
  const passwordInput = document.querySelector('#passwordInput');

  if (!form) return;

  const setStatus = (message, variant = 'info') => {
    if (!statusEl) return;
    statusEl.textContent = message;
    statusEl.className = `login-status alert alert-${variant} ${message ? '' : 'd-none'}`;
    if (!message) {
      statusEl.classList.add('d-none');
    }
  };

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const username = usernameInput.value.trim();
    const password = passwordInput.value;

    if (!username || !password) {
      setStatus('Please enter your username and password.', 'warning');
      return;
    }

    const submitButton = form.querySelector('button[type="submit"]');
    const originalText = submitButton.textContent;
    submitButton.disabled = true;
    submitButton.classList.add('btn-spinner');
    submitButton.textContent = '';
    setStatus('Signing in…', 'info');

    try {
      const result = await window.api.apiRequest('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      });

      if (result && result.access_token) {
        window.api.setAuthToken(result.access_token);
        localStorage.setItem('ck_user', JSON.stringify(result.user || { username }));
        window.ui.showToast('Signed in successfully.', 'success');
        window.location.href = '/pages/dashboard.html';
        return;
      }

      throw new Error('Unable to sign in. Please try again.');
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to sign in. Please try again.');
      setStatus(message, 'danger');
      window.ui.showToast(message, 'error');
    } finally {
      submitButton.disabled = false;
      submitButton.classList.remove('btn-spinner');
      submitButton.textContent = originalText;
    }
  });
});
