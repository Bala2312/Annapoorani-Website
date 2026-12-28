const API_BASE_URL = (() => {
  const supplied = (window.__API_BASE_URL__ || window.API_BASE_URL || localStorage.getItem('api_base_url') || '').toString().trim();
  if (supplied) {
    return supplied.replace(/\/+$/, '');
  }

  const host = window.location.hostname;
  const port = window.location.port;
  if ((host === '127.0.0.1' || host === 'localhost') && (port === '5500' || port === '3000' || port === '4173')) {
    return 'http://127.0.0.1:8000/api';
  }

  return '/api';
})();

function normalizeApiPath(path) {
  if (!path) return '/';
  if (/^https?:\/\//i.test(path)) return path;
  const trimmed = path.trim();
  if (trimmed.startsWith('/api')) {
    return trimmed.replace(/^\/api/i, '');
  }
  return trimmed;
}

function getAuthToken() {
  return null;
}

function setAuthToken() {
  localStorage.removeItem('ck_token');
}

function clearAuthToken() {
  localStorage.removeItem('ck_token');
  localStorage.removeItem('ck_user');
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  })[character]);
}

async function logoutCurrentUser() {
  try {
    await apiRequest('/auth/logout', { method: 'POST' });
  } catch (error) {
    console.error('[API] Server logout failed', error);
  }
  const target = loginPageFor();
  clearAuthToken();
  localStorage.removeItem('redirect_after_login');
  window.location.href = target;
}

// Cloudflare serves pages at clean URLs (/pages/login for /pages/login.html),
// so compare page paths with the .html put back.
function currentPagePath() {
  const path = window.location.pathname;
  if (path === '/' || path.endsWith('/') || /\.[a-z0-9]+$/i.test(path)) return path;
  return `${path}.html`;
}

function isLoginPage() {
  const path = currentPagePath();
  return path.endsWith('/pages/login.html') || path === '/signup.html';
}

// Customers sign in on /signup.html; the kitchen team on /pages/login.html.
function loginPageFor() {
  let role = '';
  try { role = (JSON.parse(localStorage.getItem('ck_user') || '{}') || {}).role || ''; } catch (error) { role = ''; }
  if (role && role !== 'customer') return '/pages/login.html';
  if (document.body && document.body.classList.contains('cx')) return '/signup.html';
  return currentPagePath().startsWith('/pages/') ? '/pages/login.html' : '/signup.html';
}

function setRedirectAfterLogin(path) {
  if (!path) return;
  localStorage.setItem('redirect_after_login', path);
}

function getRedirectAfterLogin(defaultPath = '/pages/dashboard.html') {
  const redirect = localStorage.getItem('redirect_after_login') || new URLSearchParams(window.location.search).get('redirect');
  if (!redirect) return defaultPath;
  if (!redirect.startsWith('/')) return defaultPath;
  try {
    const target = new URL(redirect, window.location.origin);
    return target.origin === window.location.origin
      ? `${target.pathname}${target.search}${target.hash}`
      : defaultPath;
  } catch {
    return defaultPath;
  }
}

function createToastStack() {
  let stack = document.getElementById('annapoorani-toast-stack');
  if (!stack) {
    stack = document.createElement('div');
    stack.id = 'annapoorani-toast-stack';
    stack.className = 'toast-stack';
    document.body.appendChild(stack);
  }
  return stack;
}

// Live updates: refresh a view in the background while the tab is visible.
// Pauses in hidden tabs (saves free-plan requests and lets the database sleep),
// refreshes immediately when the tab comes back, and backs off on errors.
function setLiveIndicator(state) {
  document.querySelectorAll('[data-live-indicator]').forEach((el) => {
    el.classList.toggle('is-offline', state === 'offline');
    el.classList.toggle('is-paused', state === 'paused');
    const label = el.querySelector('[data-live-label]');
    if (!label) return;
    if (state === 'offline') label.textContent = 'Reconnecting…';
    else if (state === 'paused') label.textContent = 'Paused';
    else label.textContent = `Live · ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}`;
  });
}

function livePoll(task, intervalMs = 10000) {
  let timer = null;
  let running = false;
  let failures = 0;
  const schedule = () => {
    window.clearTimeout(timer);
    if (document.hidden) return;
    timer = window.setTimeout(run, intervalMs * Math.min(2 ** failures, 6));
  };
  async function run() {
    if (running) return;
    if (document.hidden) { setLiveIndicator('paused'); return; }
    running = true;
    try {
      await task();
      failures = 0;
      setLiveIndicator('live');
    } catch (error) {
      failures += 1;
      setLiveIndicator('offline');
    } finally {
      running = false;
      schedule();
    }
  }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      window.clearTimeout(timer);
      setLiveIndicator('paused');
    } else {
      run();
    }
  });
  window.addEventListener('online', () => run());
  setLiveIndicator('live');
  schedule();
  return { refresh: run, stop: () => window.clearTimeout(timer) };
}

function showToast(message, type = 'success') {
  const stack = createToastStack();
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.setAttribute('role', 'status');
  toast.textContent = message;
  stack.appendChild(toast);
  window.setTimeout(() => {
    toast.remove();
    if (!stack.children.length) {
      stack.remove();
    }
  }, 2600);
}

function sanitizeUserError(error, fallback = 'Unable to complete this request. Please try again.', status = null) {
  const raw = String((error && error.message) || '').trim();
  if (!raw) return fallback;

  const lower = raw.toLowerCase();
  if (lower.includes('invalid username or password')) {
    return 'Invalid username or password.';
  }
  if (status === 401 || lower.includes('401') || lower.includes('unauthorized')) {
    return 'Your session has expired. Please sign in again.';
  }
  if (status === 403 || lower.includes('403') || lower.includes('permission')) {
    return 'You do not have permission to perform this action.';
  }
  if (status === 404 || lower.includes('not found')) {
    return 'The requested data could not be found.';
  }
  if (lower.includes('failed to fetch')) {
    return 'Unable to connect to the server. Please check that the backend is running.';
  }
  if (status === 422 || lower.includes('validation') || lower.includes('required')) {
    return 'Please check the entered values.';
  }
  if (status === 500 || lower.includes('internal server error') || lower.includes('500')) {
    return 'Something went wrong while saving. Please try again.';
  }
  if (lower.includes('network') || lower.includes('failed to fetch')) {
    return 'Unable to connect to the kitchen server. Please check that the backend is running.';
  }
  return raw;
}

// Reads are repeated quietly when the server or the phone's connection drops
// for a moment. Writes are not, unless the caller passes repeatSafe because the
// server recognises a repeat (placing an order).
const REPEAT_DELAYS_MS = [700, 2000];

async function fetchWithRepeat(url, init, repeatable) {
  for (let attempt = 0; ; attempt += 1) {
    const last = !repeatable || attempt >= REPEAT_DELAYS_MS.length;
    try {
      const response = await fetch(url, init);
      const json = (response.headers.get('content-type') || '').includes('json');
      // A 503 with a JSON answer to a write is the kitchen's own reply ("ordering is off").
      const dropped = [502, 503, 504].includes(response.status) && (init.method === 'GET' || !json);
      if (last || !dropped) return response;
    } catch (error) {
      if (last || (init.signal && init.signal.aborted)) throw error;
    }
    await new Promise((resolve) => window.setTimeout(resolve, REPEAT_DELAYS_MS[attempt]));
  }
}

async function apiRequest(path, { repeatSafe = false, ...options } = {}) {
  localStorage.removeItem('ck_token');
  const method = String(options.method || 'GET').toUpperCase();
  const headers = {
    Accept: 'application/json',
    ...(options.headers || {}),
  };

  if (!(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  if (!['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method)) {
    const csrfCookie = document.cookie
      .split('; ')
      .find((entry) => entry.startsWith('annapoorani_csrf='));
    if (csrfCookie) {
      headers['X-CSRF-Token'] = csrfCookie.slice('annapoorani_csrf='.length);
    }
  }

  const normalizedPath = normalizeApiPath(path);
  const requestUrl = `${API_BASE_URL}${normalizedPath.startsWith('/') ? normalizedPath : `/${normalizedPath}`}`;

  const response = await fetchWithRepeat(requestUrl, {
    ...options,
    method,
    credentials: 'same-origin',
    headers,
  }, method === 'GET' || repeatSafe);

  let payload = null;
  try {
    payload = await response.json();
  } catch (error) {
    payload = null;
  }

  if (!response.ok) {
    const detail = payload && (payload.detail || payload.message)
      ? payload.detail || payload.message
      : `Request failed with status ${response.status}`;
    const message = sanitizeUserError(new Error(detail), 'Unable to complete the request. Please try again.', response.status);

    if (response.status === 401 && !isLoginPage()) {
      const target = loginPageFor();
      clearAuthToken();
      setRedirectAfterLogin(window.location.pathname + window.location.search);
      window.location.href = target;
    }

    console.error('[API]', path, response.status, detail);
    throw new Error(message);
  }

  return payload;
}

function wireNotificationBell() {
  const bellButtons = document.querySelectorAll('.icon-button[aria-label="Notifications"], #notificationBell');
  if (!bellButtons.length) return;

  let panel = document.getElementById('notificationPanel');
  if (!panel) {
    panel = document.createElement('div');
    panel.id = 'notificationPanel';
    panel.className = 'notification-panel';
    panel.innerHTML = '<div class="notification-panel-header"><strong>Notifications</strong><button type="button" class="notification-close" aria-label="Close notifications">×</button></div><div class="notification-list"></div>';
    document.body.appendChild(panel);
  }

  const list = panel.querySelector('.notification-list');
  const closeButton = panel.querySelector('.notification-close');

  const closePanel = () => panel.classList.remove('open');
  closeButton.addEventListener('click', closePanel);

  const loadNotifications = async () => {
    try {
      const response = await apiRequest('/api/notifications/');
      const items = response.notifications || [];
      list.innerHTML = items.length
        ? items.map((item) => `
            <div class="notification-item ${item.is_read ? 'read' : 'unread'}">
              <div class="notification-category">${escapeHtml((item.category || 'info').toUpperCase())}</div>
                <div class="notification-title">${escapeHtml(item.title || 'Kitchen update')}</div>
                <div class="notification-message">${escapeHtml(item.message || '')}</div>
            </div>
          `).join('')
        : '<div class="notification-empty">No notifications yet.</div>';
      panel.classList.add('open');
    } catch (error) {
      const message = sanitizeUserError(error, 'Unable to open notifications.');
      showToast(message, 'warning');
      list.innerHTML = '<div class="notification-empty">Notifications are unavailable right now.</div>';
      panel.classList.add('open');
    }
  };

  bellButtons.forEach((button) => {
    button.addEventListener('click', loadNotifications);
    button.setAttribute('aria-expanded', 'false');
    button.addEventListener('click', () => {
      const isOpen = panel.classList.contains('open');
      panel.classList.toggle('open');
      button.setAttribute('aria-expanded', String(!isOpen));
    });
  });
}

document.addEventListener('DOMContentLoaded', () => {
  localStorage.removeItem('ck_token');
  const path = currentPagePath();
  const isProtectedPage = path.startsWith('/pages/') && !isLoginPage();

  if (isProtectedPage) {
    apiRequest('/auth/session')
      .then((result) => {
        if (result && result.user) {
          localStorage.setItem('ck_user', JSON.stringify(result.user));
        }
      })
      .catch(() => {});
  }

  wireNotificationBell();
});

window.api = { currentPagePath, loginPageFor, apiRequest, getAuthToken, setAuthToken, clearAuthToken, logoutCurrentUser, setRedirectAfterLogin, getRedirectAfterLogin, livePoll };
// Order status in words a customer understands.
function orderStatusText(status) {
  const words = {
    payment_pending: 'waiting for payment',
    placed: 'received',
    included_in_batch: 'in the kitchen queue',
    confirmed: 'accepted, cooking',
    preparing: 'cooking',
    ready: 'packed',
    out_for_delivery: 'out for delivery',
    fulfilled: 'delivered',
  };
  return words[status] || String(status || '').replace(/_/g, ' ');
}

window.ui = { showToast, sanitizeUserError, escapeHtml, orderStatusText };
