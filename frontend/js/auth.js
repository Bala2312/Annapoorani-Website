document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#loginForm');
  const signupForm = document.querySelector('#signupForm');
  const statusEl = document.querySelector('#loginStatus');
  const signupStatusEl = document.querySelector('#signupStatus');
  const usernameInput = document.querySelector('#usernameInput');
  const passwordInput = document.querySelector('#passwordInput');
  const toggleButton = document.querySelector('#toggleAuthMode');
  const authTitle = document.querySelector('#authTitle');
  const authSubtitle = document.querySelector('#authSubtitle');
  const mfaForm = document.querySelector('#adminMfaForm');
  const resetRequestForm = document.querySelector('#passwordResetRequestForm');
  const resetConfirmForm = document.querySelector('#passwordResetConfirmForm');
  let mfaChallengeToken = '';
  let mfaEnrollmentPending = false;

  const setStatus = (element, message, variant = 'info') => {
    if (!element) return;
    element.textContent = message;
    element.className = `login-status alert alert-${variant} ${message ? '' : 'd-none'}`;
    if (!message) {
      element.classList.add('d-none');
    }
  };

  const switchMode = (showSignup) => {
    mfaForm?.classList.add('d-none');
    resetRequestForm?.classList.add('d-none');
    resetConfirmForm?.classList.add('d-none');
    form?.classList.remove('d-none');
    toggleButton?.classList.remove('d-none');
    if (form) form.classList.toggle('d-none', showSignup);
    if (signupForm) signupForm.classList.toggle('d-none', !showSignup);
    if (authTitle) authTitle.textContent = showSignup ? 'Create account' : 'Welcome back';
    if (authSubtitle) authSubtitle.textContent = showSignup ? 'Create a customer account' : 'Kitchen team login';
    if (toggleButton) toggleButton.textContent = showSignup ? 'Login' : 'Sign Up';
    setStatus(statusEl, '');
    setStatus(signupStatusEl, '');
  };

  if (toggleButton) {
    toggleButton.addEventListener('click', () => {
      const signupVisible = signupForm && !signupForm.classList.contains('d-none');
      switchMode(!signupVisible);
    });
  }

  if (form) {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const username = usernameInput.value.trim();
      const password = passwordInput.value;

      if (!username || !password) {
        setStatus(statusEl, 'Please enter your username and password.', 'warning');
        return;
      }

      const submitButton = form.querySelector('button[type="submit"]');
      const originalText = submitButton.textContent;
      submitButton.disabled = true;
      submitButton.classList.add('btn-spinner');
      submitButton.textContent = '';
      setStatus(statusEl, 'Signing in…', 'info');

      try {
        const result = await window.api.apiRequest('/auth/login', {
          method: 'POST',
          body: JSON.stringify({ username, password }),
        });

        if (result?.challenge_token && (result.mfa_required || result.mfa_setup_required)) {
          mfaChallengeToken = result.challenge_token;
          mfaEnrollmentPending = Boolean(result.mfa_setup_required);
          form.classList.add('d-none');
          signupForm?.classList.add('d-none');
          toggleButton?.classList.add('d-none');
          mfaForm.classList.remove('d-none');
          setStatus(document.querySelector('#adminMfaStatus'), '');
          if (mfaEnrollmentPending) {
            const setup = await window.api.apiRequest('/auth/admin/mfa/setup-login', {
              method: 'POST',
              body: JSON.stringify({ challenge_token: mfaChallengeToken }),
            });
            document.querySelector('#loginMfaSecret').textContent = setup.secret;
            document.querySelector('#loginMfaUri').textContent = setup.otpauth_uri;
            document.querySelector('#loginMfaEnrollment').classList.remove('d-none');
            document.querySelector('#adminMfaCode').setAttribute('inputmode', 'numeric');
          } else {
            document.querySelector('#loginMfaEnrollment').classList.add('d-none');
            document.querySelector('#adminMfaCode').removeAttribute('inputmode');
          }
          document.querySelector('#adminMfaCode').focus();
          return;
        }

        if (result && result.access_token) {
          window.api.setAuthToken(result.access_token);
          localStorage.setItem('ck_user', JSON.stringify(result.user || { username }));
          const defaultRedirect = result.user?.role === 'customer' ? '/menu.html' : '/pages/dashboard.html';
          const redirectPath = window.api.getRedirectAfterLogin(defaultRedirect);
          localStorage.removeItem('redirect_after_login');
          window.ui.showToast('Signed in successfully.', 'success');
          window.location.href = redirectPath;
          return;
        }

        throw new Error('Unable to sign in. Please try again.');
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to sign in. Please try again.');
        setStatus(mfaChallengeToken ? document.querySelector('#adminMfaStatus') : statusEl, message, 'danger');
        window.ui.showToast(message, 'error');
      } finally {
        submitButton.disabled = false;
        submitButton.classList.remove('btn-spinner');
        submitButton.textContent = originalText;
      }
    });
  }

  mfaForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitButton = mfaForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    try {
      const result = await window.api.apiRequest(
        mfaEnrollmentPending ? '/auth/admin/mfa/confirm-login' : '/auth/admin/mfa/verify-login',
        {
          method: 'POST',
          body: JSON.stringify({
            challenge_token: mfaChallengeToken,
            code: document.querySelector('#adminMfaCode').value.trim(),
          }),
        },
      );
      if (!result?.access_token) throw new Error('Unable to verify administrator MFA.');
      window.api.setAuthToken(result.access_token);
      localStorage.setItem('ck_user', JSON.stringify(result.user || {}));
      if (result.recovery_codes?.length) {
        window.alert(`Save these one-time administrator recovery codes now. They will not be shown again:\n\n${result.recovery_codes.join('\n')}`);
      }
      window.ui.showToast('Signed in successfully.', 'success');
      window.location.href = window.api.getRedirectAfterLogin('/pages/dashboard.html');
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to verify administrator MFA.');
      setStatus(document.querySelector('#adminMfaStatus'), message, 'danger');
    } finally {
      submitButton.disabled = false;
    }
  });

  document.querySelector('#cancelAdminMfa')?.addEventListener('click', () => {
    mfaChallengeToken = '';
    mfaEnrollmentPending = false;
    mfaForm.classList.add('d-none');
    form.classList.remove('d-none');
    toggleButton?.classList.remove('d-none');
    mfaForm.reset();
  });

  document.querySelector('#forgotPasswordLink')?.addEventListener('click', () => {
    form.classList.add('d-none');
    signupForm?.classList.add('d-none');
    toggleButton?.classList.add('d-none');
    resetRequestForm.classList.remove('d-none');
  });

  resetRequestForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitButton = resetRequestForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    try {
      const result = await window.api.apiRequest('/auth/password-reset/request', {
        method: 'POST',
        body: JSON.stringify({ email: document.querySelector('#resetRequestEmail').value.trim() }),
      });
      setStatus(document.querySelector('#passwordResetRequestStatus'), result.message, 'success');
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to request a password reset.');
      setStatus(document.querySelector('#passwordResetRequestStatus'), message, 'danger');
    } finally {
      submitButton.disabled = false;
    }
  });

  resetConfirmForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const password = document.querySelector('#resetNewPassword').value;
    if (
      password.length < 6
      || !/[A-Z]/.test(password)
      || !/[a-z]/.test(password)
      || !/\d/.test(password)
    ) {
      setStatus(document.querySelector('#passwordResetConfirmStatus'), 'Password needs a capital letter, a small letter and a number (6+ characters for customers, 12+ for the kitchen team).', 'warning');
      return;
    }
    const submitButton = resetConfirmForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    try {
      const result = await window.api.apiRequest('/auth/password-reset/confirm', {
        method: 'POST',
        body: JSON.stringify({
          token: document.querySelector('#passwordResetToken').value,
          new_password: password,
        }),
      });
      setStatus(document.querySelector('#passwordResetConfirmStatus'), result.message, 'success');
      document.querySelector('#passwordResetToken').value = '';
      resetConfirmForm.reset();
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to reset your password.');
      setStatus(document.querySelector('#passwordResetConfirmStatus'), message, 'danger');
    } finally {
      submitButton.disabled = false;
    }
  });

  document.querySelectorAll('[data-back-to-login]').forEach((button) => {
    button.addEventListener('click', () => {
      window.history.replaceState({}, '', '/pages/login.html');
      resetRequestForm?.classList.add('d-none');
      resetConfirmForm?.classList.add('d-none');
      form?.classList.remove('d-none');
      toggleButton?.classList.remove('d-none');
    });
  });

  if (window.location.hash === '#forgot') {
    document.querySelector('#forgotPasswordLink')?.click();
  }

  const resetToken = new URLSearchParams(window.location.hash.slice(1)).get('reset_token');
  if (resetToken) {
    form?.classList.add('d-none');
    signupForm?.classList.add('d-none');
    toggleButton?.classList.add('d-none');
    document.querySelector('#passwordResetToken').value = resetToken;
    resetConfirmForm?.classList.remove('d-none');
  }

  if (signupForm) {
    const sendOtpButton = document.querySelector('#sendOtpButton');
    const otpChannel = document.querySelector('#signupOtpChannel');
    otpChannel?.addEventListener('change', () => {
      sendOtpButton.textContent = otpChannel.value === 'email' ? 'Send Email OTP' : 'Send SMS OTP';
    });

    sendOtpButton.addEventListener('click', async () => {
      const mobile = document.querySelector('#signupMobile').value.trim();
      const email = document.querySelector('#signupEmail').value.trim();
      const channel = otpChannel?.value || 'email';
      if (channel === 'sms' && !mobile) {
        setStatus(signupStatusEl, 'Please enter a mobile number before requesting SMS OTP.', 'warning');
        return;
      }
      if (channel === 'email' && !email.includes('@')) {
        setStatus(signupStatusEl, 'Please enter a valid email address before requesting Email OTP.', 'warning');
        return;
      }

      sendOtpButton.disabled = true;
      sendOtpButton.textContent = 'Sending…';
      setStatus(signupStatusEl, 'Sending OTP…', 'info');

      try {
        const result = channel === 'email'
          ? await window.api.apiRequest('/auth/send-email-otp', {
              method: 'POST',
              body: JSON.stringify({ email }),
            })
          : await window.api.apiRequest('/auth/send-otp', {
              method: 'POST',
              body: JSON.stringify({ mobile_number: mobile }),
            });

        if (result && result.status === 'sent') {
          const otpHint = result.dev_otp || result.debug_otp || 'Use the OTP from your SMS or mock provider.';
          setStatus(signupStatusEl, `OTP sent. ${otpHint ? `Code: ${otpHint}` : 'Check your mobile device.'}`, 'success');
          document.querySelector('#signupOtp').focus();
          return;
        }

        if (result && result.status === 'config_required') {
          throw new Error(result.message || 'SMS provider is not configured.');
        }

        throw new Error('Unable to send OTP.');
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to send OTP. Please check the mobile number and provider configuration.');
        setStatus(signupStatusEl, message, 'danger');
      } finally {
        sendOtpButton.disabled = false;
        sendOtpButton.textContent = 'Send OTP';
      }
    });

    signupForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const fullName = document.querySelector('#signupName').value.trim();
      const username = document.querySelector('#signupUsername').value.trim();
      const mobile = document.querySelector('#signupMobile').value.trim();
      const email = document.querySelector('#signupEmail').value.trim();
      const password = document.querySelector('#signupPassword').value;
      const otp = document.querySelector('#signupOtp').value.trim();
      const verificationChannel = document.querySelector('#signupOtpChannel')?.value || 'email';

      if (!fullName || !username || !mobile || !email || !password) {
        setStatus(signupStatusEl, 'Please complete all sign-up fields.', 'warning');
        return;
      }
      if (
        password.length < 12
        || !/[A-Z]/.test(password)
        || !/[a-z]/.test(password)
        || !/\d/.test(password)
      ) {
        setStatus(signupStatusEl, 'Password must be at least 12 characters and include upper-case, lower-case, and a number.', 'warning');
        return;
      }
      if (!email.includes('@')) {
        setStatus(signupStatusEl, 'Please enter a valid email address.', 'warning');
        return;
      }
      if (!otp) {
        setStatus(signupStatusEl, 'Please request and enter an OTP before creating the account.', 'warning');
        return;
      }

      const submitButton = signupForm.querySelector('button[type="submit"]');
      const originalText = submitButton.textContent;
      submitButton.disabled = true;
      submitButton.textContent = 'Creating…';
      setStatus(signupStatusEl, 'Creating your account…', 'info');

      try {
        const result = await window.api.apiRequest('/auth/register', {
          method: 'POST',
          body: JSON.stringify({
            full_name: fullName,
            username,
            mobile_number: mobile,
            email,
            password,
            otp,
            verification_channel: verificationChannel,
            account_type: 'customer',
          }),
        });

        if (result && result.user) {
          setStatus(signupStatusEl, 'Account created successfully. You can sign in now.', 'success');
          signupForm.reset();
          switchMode(false);
          if (usernameInput) usernameInput.value = result.user.username || username;
          if (passwordInput) passwordInput.focus();
          return;
        }
        throw new Error('Unable to create account.');
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to create account. Please try again.');
        setStatus(signupStatusEl, message, 'danger');
        window.ui.showToast(message, 'error');
      } finally {
        submitButton.disabled = false;
        submitButton.textContent = originalText;
      }
    });
  }
});
