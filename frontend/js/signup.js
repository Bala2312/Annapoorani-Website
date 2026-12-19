// Customer sign-up: email + mobile -> email code -> 4-step profile builder
// -> account created and signed in. Also the customer log-in tab.
(function () {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const SPICE = ['No spice', 'Mild', 'Medium', 'Spicy', 'Extra spicy'];
  const CITIES = ['Chennai', 'Coimbatore', 'Madurai', 'Tiruchirappalli', 'Salem', 'Tirunelveli', 'Vellore', 'Erode', 'Thanjavur', 'Puducherry', 'Bengaluru', 'Other…'];
  const state = { email: '', mobile: '', token: '', step: 0, city: 'Chennai' };

  function nextPath(role) {
    const next = new URLSearchParams(window.location.search).get('next') || localStorage.getItem('redirect_after_login') || '';
    localStorage.removeItem('redirect_after_login');
    const safe = next.startsWith('/') && !next.startsWith('//') ? next : '';
    if (role && role !== 'customer') return safe && safe.startsWith('/pages/') ? safe : '/pages/dashboard.html';
    return safe && !safe.startsWith('/signup') ? safe : '/menu.html';
  }

  // Already signed in: go straight on.
  try {
    const user = JSON.parse(localStorage.getItem('ck_user') || 'null');
    if (user && user.role) {
      window.api.apiRequest('/auth/session').then((result) => {
        if (result && result.user) window.location.replace(nextPath(result.user.role));
      }).catch(() => localStorage.removeItem('ck_user'));
    }
  } catch (error) { /* ignore */ }

  function setStatus(el, message, kind = 'info') {
    if (!message) { el.classList.add('d-none'); el.textContent = ''; return; }
    el.textContent = message;
    el.className = `su-status is-${kind}`;
  }
  function busy(button, on) {
    button.disabled = on;
    button.classList.toggle('is-busy', on);
  }
  function bad(input) {
    input.classList.remove('is-bad');
    void input.offsetWidth;
    input.classList.add('is-bad');
    input.focus();
  }
  document.addEventListener('input', (event) => event.target.classList && event.target.classList.remove('is-bad'));

  // ---------- 3D tilt + shine ----------
  function setupTilt() {
    if (reduceMotion || !window.matchMedia('(pointer: fine)').matches) return;
    document.addEventListener('pointermove', (event) => {
      const card = event.target.closest && event.target.closest('.su-tilt');
      $$('.su-tilt').forEach((el) => {
        if (el !== card) { el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg'); }
      });
      if (!card || (card.classList.contains('su-panel') && !card.classList.contains('is-current'))) return;
      const rect = card.getBoundingClientRect();
      const x = (event.clientX - rect.left) / rect.width;
      const y = (event.clientY - rect.top) / rect.height;
      card.style.setProperty('--ry', `${(x - 0.5) * 7}deg`);
      card.style.setProperty('--rx', `${(0.5 - y) * 6}deg`);
      card.style.setProperty('--mx', `${x * 100}%`);
      card.style.setProperty('--my', `${y * 100}%`);
    }, { passive: true });
  }

  // ---------- gold sparks ----------
  function setupSparks() {
    const canvas = $('.su-sparks');
    if (!canvas || reduceMotion) return;
    const ctx = canvas.getContext('2d');
    let sparks = [];
    const resize = () => {
      canvas.width = window.innerWidth * devicePixelRatio;
      canvas.height = window.innerHeight * devicePixelRatio;
      sparks = Array.from({ length: Math.min(70, Math.round(window.innerWidth / 18)) }, () => ({
        x: Math.random() * canvas.width, y: Math.random() * canvas.height,
        r: (Math.random() * 1.8 + 0.4) * devicePixelRatio, v: (Math.random() * 0.35 + 0.08) * devicePixelRatio,
        p: Math.random() * Math.PI * 2,
      }));
    };
    resize();
    window.addEventListener('resize', resize);
    const tick = () => {
      if (!document.hidden) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        sparks.forEach((s) => {
          s.y -= s.v; s.p += 0.03;
          if (s.y < -10) { s.y = canvas.height + 10; s.x = Math.random() * canvas.width; }
          ctx.globalAlpha = 0.35 + Math.sin(s.p) * 0.3;
          ctx.fillStyle = '#f1d65a';
          ctx.beginPath(); ctx.arc(s.x + Math.sin(s.p) * 6, s.y, s.r, 0, Math.PI * 2); ctx.fill();
        });
      }
      window.requestAnimationFrame(tick);
    };
    tick();
  }

  // ---------- tabs ----------
  function showTab(login) {
    $('.su-tabs').classList.toggle('is-login', login);
    $('#tabSignup').classList.toggle('is-active', !login);
    $('#tabLogin').classList.toggle('is-active', login);
    $('#tabSignup').setAttribute('aria-selected', String(!login));
    $('#tabLogin').setAttribute('aria-selected', String(login));
    $('#signupPane').classList.toggle('d-none', login);
    $('#loginPane').classList.toggle('d-none', !login);
    setStatus($('#authStatus'), '');
    (login ? $('#loginUsername') : $('#signupEmail')).focus();
  }

  // ---------- step 1: send code ----------
  const mobileDigits = (value) => value.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '');
  async function sendCode(button) {
    const email = $('#signupEmail').value.trim().toLowerCase();
    const mobile = mobileDigits($('#signupMobile').value);
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { bad($('#signupEmail')); setStatus($('#authStatus'), 'Enter a valid email address.', 'bad'); return false; }
    if (!/^[6-9]\d{9}$/.test(mobile)) { bad($('#signupMobile')); setStatus($('#authStatus'), 'Enter your 10-digit mobile number.', 'bad'); return false; }
    busy(button, true);
    setStatus($('#authStatus'), 'Sending your code…');
    try {
      await window.api.apiRequest('/auth/customer/signup/start', {
        method: 'POST', body: JSON.stringify({ email, mobile_number: `+91${mobile}` }),
      });
      state.email = email;
      state.mobile = `+91${mobile}`;
      setStatus($('#authStatus'), `Code sent. Check your inbox (and the spam folder) for an email from Sri Annapoorani.`, 'ok');
      return true;
    } catch (error) {
      setStatus($('#authStatus'), error.message, 'bad');
      return false;
    } finally {
      busy(button, false);
    }
  }

  let resendTimer = 0;
  function startResendCountdown() {
    const button = $('#resendBtn');
    let left = 60;
    button.disabled = true;
    button.innerHTML = 'Resend code in <b id="resendTimer">60</b>s';
    window.clearInterval(resendTimer);
    resendTimer = window.setInterval(() => {
      left -= 1;
      if (left <= 0) {
        window.clearInterval(resendTimer);
        button.disabled = false;
        button.textContent = 'Resend code';
      } else {
        $('#resendTimer').textContent = String(left);
      }
    }, 1000);
  }

  // ---------- step 2: OTP boxes ----------
  function setupOtpBoxes() {
    const boxes = $$('#otpBoxes input');
    const fill = (text, from = 0) => {
      const digits = text.replace(/\D/g, '').slice(0, 6 - from).split('');
      digits.forEach((digit, i) => { boxes[from + i].value = digit; boxes[from + i].classList.add('is-filled'); });
      const next = Math.min(from + digits.length, 5);
      boxes[next].focus();
      if (boxes.every((box) => box.value)) $('#otpForm').requestSubmit();
    };
    boxes.forEach((box, index) => {
      box.addEventListener('input', () => {
        const value = box.value.replace(/\D/g, '');
        box.value = '';
        box.classList.remove('is-filled');
        $('#otpBoxes').classList.remove('is-bad');
        if (value) fill(value, index);
      });
      box.addEventListener('keydown', (event) => {
        if (event.key === 'Backspace' && !box.value && index > 0) { boxes[index - 1].value = ''; boxes[index - 1].classList.remove('is-filled'); boxes[index - 1].focus(); event.preventDefault(); }
        if (event.key === 'ArrowLeft' && index > 0) boxes[index - 1].focus();
        if (event.key === 'ArrowRight' && index < 5) boxes[index + 1].focus();
      });
      box.addEventListener('paste', (event) => {
        event.preventDefault();
        fill((event.clipboardData || window.clipboardData).getData('text'), index);
      });
    });
    return boxes;
  }

  // ---------- step 3: builder ----------
  function goStep(step) {
    const panels = $$('.su-panel');
    state.step = Math.max(0, Math.min(step, panels.length - 1));
    panels.forEach((panel, index) => {
      panel.classList.toggle('is-current', index === state.step);
      panel.classList.toggle('is-left', index < state.step);
      panel.setAttribute('aria-hidden', String(index !== state.step));
      panel.inert = index !== state.step;
    });
    $$('#stepDots li').forEach((dot, index) => {
      dot.classList.toggle('is-active', index === state.step);
      dot.classList.toggle('is-done', index < state.step);
    });
    $('#progressFill').style.width = `${(state.step / (panels.length - 1)) * 100}%`;
    setStatus($('#builderStatus'), '');
    const first = panels[state.step].querySelector('input:not([type="checkbox"]):not([type="range"])');
    window.setTimeout(() => first && first.focus({ preventScroll: true }), 350);
    $('#builder').scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
  }

  function validateStep(step) {
    const need = (selector, test, message) => {
      const input = $(selector);
      if (!test(input.value.trim())) { bad(input); setStatus($('#builderStatus'), message, 'bad'); return false; }
      return true;
    };
    if (step === 0) {
      return need('#fullName', (v) => v.length >= 2, 'Tell us your name.')
        && need('#altPhone', (v) => !v || /^[6-9]\d{9}$/.test(v.replace(/\D/g, '')), 'Alternate phone must be a 10-digit number.');
    }
    if (step === 1) {
      if (state.city === 'Other…' && !need('#cityOther', (v) => v.length >= 2, 'Type your city.')) return false;
      return need('#houseFlat', (v) => v.length >= 1, 'Add your door or flat number.')
        && need('#street', (v) => v.length >= 2, 'Add your street.')
        && need('#area', (v) => v.length >= 2, 'Add your area or locality.')
        && need('#pinCode', (v) => /^\d{6}$/.test(v), 'PIN code must be 6 digits.');
    }
    return true;
  }

  function setupChips(rootSelector, single) {
    const root = $(rootSelector);
    root.addEventListener('click', (event) => {
      const chip = event.target.closest('.su-chip');
      if (!chip) return;
      if (single) {
        $$('.su-chip', root).forEach((c) => { c.classList.toggle('is-on', c === chip); c.setAttribute('aria-checked', String(c === chip)); });
      } else {
        const on = !chip.classList.contains('is-on');
        chip.classList.toggle('is-on', on);
        chip.setAttribute('aria-pressed', String(on));
      }
    });
    return () => $$('.su-chip.is-on', root).map((c) => c.dataset.value);
  }

  function setupCityPicker() {
    const picker = $('#cityPicker');
    const button = $('.su-select-btn', picker);
    const list = $('.su-select-list', picker);
    list.innerHTML = CITIES.map((city, i) => `<li role="option" id="city-${i}" aria-selected="${city === state.city}">${city}</li>`).join('');
    const items = $$('li', list);
    let focus = 0;
    const open = (on) => {
      picker.classList.toggle('is-open', on);
      button.setAttribute('aria-expanded', String(on));
      if (on) { focus = Math.max(0, CITIES.indexOf(state.city)); mark(); list.focus(); }
    };
    const mark = () => { items.forEach((li, i) => li.classList.toggle('is-focus', i === focus)); list.setAttribute('aria-activedescendant', `city-${focus}`); items[focus].scrollIntoView({ block: 'nearest' }); };
    const choose = (i) => {
      state.city = CITIES[i];
      $('#cityValue').textContent = state.city === 'Other…' ? 'Other' : state.city;
      items.forEach((li, j) => li.setAttribute('aria-selected', String(i === j)));
      $('#cityOther').classList.toggle('d-none', state.city !== 'Other…');
      open(false);
      if (state.city === 'Other…') $('#cityOther').focus(); else button.focus();
    };
    button.addEventListener('click', () => open(!picker.classList.contains('is-open')));
    list.addEventListener('click', (event) => { const li = event.target.closest('li'); if (li) choose(items.indexOf(li)); });
    list.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown') { focus = Math.min(items.length - 1, focus + 1); mark(); event.preventDefault(); }
      else if (event.key === 'ArrowUp') { focus = Math.max(0, focus - 1); mark(); event.preventDefault(); }
      else if (event.key === 'Enter' || event.key === ' ') { choose(focus); event.preventDefault(); }
      else if (event.key === 'Escape') { open(false); button.focus(); }
    });
    document.addEventListener('click', (event) => { if (!picker.contains(event.target)) open(false); });
  }

  function setupSpice() {
    const range = $('#spiceLevel');
    const update = () => {
      const level = Number(range.value);
      $('#spiceName').textContent = SPICE[level];
      range.setAttribute('aria-valuetext', SPICE[level]);
      $$('#chillies i').forEach((chili, i) => chili.classList.toggle('is-on', i < level));
    };
    range.addEventListener('input', update);
    update();
  }

  const RULES = {
    length: (p) => p.length >= 6,
    upper: (p) => /[A-Z]/.test(p),
    lower: (p) => /[a-z]/.test(p),
    digit: (p) => /\d/.test(p),
    special: (p) => /[^A-Za-z0-9\s]/.test(p),
    space: (p) => !/\s/.test(p),
  };
  const passwordOk = (p) => Object.values(RULES).every((rule) => rule(p));
  function setupPassword() {
    const password = $('#password');
    const confirm = $('#confirmPassword');
    const update = () => {
      const value = password.value;
      let passed = 0;
      $$('#passwordRules li').forEach((li) => {
        const ok = RULES[li.dataset.rule](value);
        li.classList.toggle('is-ok', ok);
        if (ok) passed += 1;
      });
      const fill = $('#meterFill');
      fill.style.width = value ? `${(passed / 6) * 100}%` : '0';
      fill.style.backgroundPosition = `${100 - (passed / 6) * 100}% 0`;
      const match = $('#matchState');
      if (!confirm.value) { match.textContent = ''; match.className = 'su-avail'; }
      else if (confirm.value === value) { match.textContent = '✓ matches'; match.className = 'su-avail is-ok'; }
      else { match.textContent = '✗ does not match'; match.className = 'su-avail is-bad'; }
    };
    password.addEventListener('input', update);
    confirm.addEventListener('input', update);
    $$('[data-eye]').forEach((eye) => eye.addEventListener('click', () => {
      const input = document.getElementById(eye.dataset.eye);
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      eye.classList.toggle('is-on', show);
      eye.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    }));
  }

  function setupUsername() {
    const input = $('#username');
    const label = $('#usernameAvail');
    let timer = 0;
    let seq = 0;
    input.addEventListener('input', () => {
      window.clearTimeout(timer);
      const value = input.value.trim();
      if (value.length < 3) { label.textContent = value ? 'at least 3 characters' : ''; label.className = 'su-avail is-bad'; return; }
      if (!/^[A-Za-z0-9_.-]+$/.test(value)) { label.textContent = 'letters, numbers, . _ - only'; label.className = 'su-avail is-bad'; return; }
      label.textContent = 'checking…'; label.className = 'su-avail';
      const mine = ++seq;
      timer = window.setTimeout(async () => {
        try {
          const result = await window.api.apiRequest(`/auth/customer/username-available?username=${encodeURIComponent(value)}`);
          if (mine !== seq) return;
          label.textContent = result.available ? '✓ available' : '✗ taken';
          label.className = `su-avail ${result.available ? 'is-ok' : 'is-bad'}`;
        } catch (error) { label.textContent = ''; }
      }, 350);
    });
  }

  function openBuilder() {
    $('#authCard').classList.add('d-none');
    $('#builder').classList.remove('d-none');
    $('#verifiedEmail').textContent = state.email;
    $('#verifiedMobile').textContent = state.mobile;
    const suggested = state.email.split('@')[0].replace(/[^A-Za-z0-9_.-]/g, '').slice(0, 30);
    if (suggested.length >= 3) { $('#username').value = suggested; $('#username').dispatchEvent(new Event('input')); }
    goStep(0);
  }

  async function login(event) {
    event.preventDefault();
    const username = $('#loginUsername').value.trim();
    const password = $('#loginPassword').value;
    if (!username) { bad($('#loginUsername')); return; }
    if (!password) { bad($('#loginPassword')); return; }
    const button = $('#loginBtn');
    busy(button, true);
    setStatus($('#authStatus'), 'Signing you in…');
    try {
      const result = await window.api.apiRequest('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) });
      if (!result || !result.user) throw new Error('Unable to sign in. Please try again.');
      localStorage.setItem('ck_user', JSON.stringify(result.user));
      setStatus($('#authStatus'), `Welcome back, ${result.user.name || result.user.username}!`, 'ok');
      window.location.href = nextPath(result.user.role);
    } catch (error) {
      setStatus($('#authStatus'), error.message, 'bad');
    } finally {
      busy(button, false);
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    setupTilt();
    setupSparks();
    const boxes = setupOtpBoxes();
    const labelValue = setupChips('#labelChips', true);
    const instructionValues = setupChips('#instructionChips', false);
    const dietValues = setupChips('#dietChips', false);
    setupCityPicker();
    setupSpice();
    setupPassword();
    setupUsername();
    $$('#builder .su-panel').forEach((panel, i) => { panel.inert = i !== 0; });

    $('#tabSignup').addEventListener('click', () => showTab(false));
    $('#tabLogin').addEventListener('click', () => showTab(true));
    if (window.location.hash === '#login') showTab(true);
    $('#signupMobile').addEventListener('input', (event) => { event.target.value = event.target.value.replace(/\D/g, '').slice(0, 10); });
    $('#pinCode').addEventListener('input', (event) => { event.target.value = event.target.value.replace(/\D/g, '').slice(0, 6); });
    $('#altPhone').addEventListener('input', (event) => { event.target.value = event.target.value.replace(/\D/g, '').slice(0, 10); });

    $('#startForm').addEventListener('submit', async (event) => {
      event.preventDefault();
      if (await sendCode($('#sendCodeBtn'))) {
        $('#startForm').classList.add('d-none');
        $('#otpForm').classList.remove('d-none');
        $('#otpEmailShown').textContent = state.email;
        boxes.forEach((box) => { box.value = ''; box.classList.remove('is-filled'); });
        boxes[0].focus();
        startResendCountdown();
      }
    });
    $('#changeEmailBtn').addEventListener('click', () => {
      $('#otpForm').classList.add('d-none');
      $('#startForm').classList.remove('d-none');
      setStatus($('#authStatus'), '');
      $('#signupEmail').focus();
    });
    $('#resendBtn').addEventListener('click', async () => {
      if (await sendCode($('#resendBtn'))) startResendCountdown();
    });
    $('#otpForm').addEventListener('submit', async (event) => {
      event.preventDefault();
      const otp = boxes.map((box) => box.value).join('');
      if (otp.length !== 6) { $('#otpBoxes').classList.add('is-bad'); boxes[otp.length].focus(); return; }
      const button = $('#verifyBtn');
      if (button.disabled) return;
      busy(button, true);
      try {
        const result = await window.api.apiRequest('/auth/customer/signup/verify', {
          method: 'POST', body: JSON.stringify({ email: state.email, mobile_number: state.mobile, otp }),
        });
        state.token = result.signup_token;
        window.clearInterval(resendTimer);
        setStatus($('#authStatus'), '');
        openBuilder();
      } catch (error) {
        $('#otpBoxes').classList.remove('is-bad');
        void $('#otpBoxes').offsetWidth;
        $('#otpBoxes').classList.add('is-bad');
        setStatus($('#authStatus'), error.message, 'bad');
        boxes.forEach((box) => { box.value = ''; box.classList.remove('is-filled'); });
        boxes[0].focus();
      } finally {
        busy(button, false);
      }
    });
    $('#loginForm').addEventListener('submit', login);

    $('#profileForm').addEventListener('click', (event) => {
      if (event.target.closest('[data-next]')) { if (validateStep(state.step)) goStep(state.step + 1); }
      if (event.target.closest('[data-back]')) goStep(state.step - 1);
    });
    $('#profileForm').addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && event.target.tagName === 'INPUT' && state.step < 3) {
        event.preventDefault();
        if (validateStep(state.step)) goStep(state.step + 1);
      }
    });

    $('#profileForm').addEventListener('submit', async (event) => {
      event.preventDefault();
      for (let step = 0; step < 3; step += 1) {
        if (!validateStep(step)) { goStep(step); validateStep(step); return; }
      }
      const username = $('#username').value.trim();
      const password = $('#password').value;
      const confirm = $('#confirmPassword').value;
      const status = $('#builderStatus');
      if (!/^[A-Za-z0-9_.-]{3,50}$/.test(username)) { bad($('#username')); setStatus(status, 'Pick a username of 3+ letters or numbers (. _ - allowed).', 'bad'); return; }
      if (!passwordOk(password)) { bad($('#password')); setStatus(status, 'Your password needs every rule ticked green.', 'bad'); return; }
      if (password !== confirm) { bad($('#confirmPassword')); setStatus(status, 'The two passwords do not match.', 'bad'); return; }
      const button = $('#createBtn');
      busy(button, true);
      setStatus(status, 'Creating your account…');
      const city = state.city === 'Other…' ? $('#cityOther').value.trim() : state.city;
      try {
        const result = await window.api.apiRequest('/auth/customer/signup/complete', {
          method: 'POST',
          body: JSON.stringify({
            signup_token: state.token,
            full_name: $('#fullName').value.trim(),
            username,
            password,
            confirm_password: confirm,
            alternate_phone: $('#altPhone').value.trim(),
            address_label: labelValue()[0] || 'Home',
            house_flat: $('#houseFlat').value.trim(),
            street: $('#street').value.trim(),
            area: $('#area').value.trim(),
            city,
            pin_code: $('#pinCode').value.trim(),
            landmark: $('#landmark').value.trim(),
            delivery_instructions: instructionValues().join('; '),
            dietary_preferences: dietValues().join(', '),
            allergy_notes: $('#allergies').value.trim(),
            spice_level: Number($('#spiceLevel').value),
            order_email_notifications: $('#emailUpdates').checked,
          }),
        });
        localStorage.setItem('ck_user', JSON.stringify(result.user));
        $('#welcomeName').textContent = (result.user.name || username).split(' ')[0];
        $('#celebrate').classList.remove('d-none');
        window.setTimeout(() => { window.location.href = nextPath('customer'); }, reduceMotion ? 600 : 2200);
      } catch (error) {
        setStatus(status, error.message, 'bad');
        if (/verification expired/i.test(error.message)) {
          window.setTimeout(() => window.location.reload(), 2500);
        }
      } finally {
        busy(button, false);
      }
    });
  });
})();
