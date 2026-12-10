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
  return localStorage.getItem('ck_token');
}

function setAuthToken(token) {
  if (token) {
    localStorage.setItem('ck_token', token);
  } else {
    localStorage.removeItem('ck_token');
  }
}

function clearAuthToken() {
  localStorage.removeItem('ck_token');
  localStorage.removeItem('ck_user');
}

async function logoutCurrentUser() {
  const token = getAuthToken();
  if (token) {
    try {
      const response = await fetch(`${API_BASE_URL}/auth/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' },
      });
      if (!response.ok && response.status !== 401) {
        console.error('[API] Server logout failed with status', response.status);
      }
    } catch (error) {
      console.error('[API] Server logout request failed', error);
    }
  }
  clearAuthToken();
  localStorage.removeItem('redirect_after_login');
  window.location.href = '/pages/login.html';
}

function setRedirectAfterLogin(path) {
  if (!path) return;
  localStorage.setItem('redirect_after_login', path);
}

function getRedirectAfterLogin(defaultPath = '/pages/dashboard.html') {
  const redirect = localStorage.getItem('redirect_after_login') || new URLSearchParams(window.location.search).get('redirect');
  if (!redirect) return defaultPath;
  return redirect.startsWith('/') ? redirect : defaultPath;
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
  if (status === 401 || lower.includes('401') || lower.includes('unauthorized') || lower.includes('invalid username or password')) {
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

async function apiRequest(path, options = {}) {
  const token = getAuthToken();
  const headers = {
    Accept: 'application/json',
    ...(options.headers || {}),
  };

  if (!(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const normalizedPath = normalizeApiPath(path);
  const requestUrl = `${API_BASE_URL}${normalizedPath.startsWith('/') ? normalizedPath : `/${normalizedPath}`}`;

  const response = await fetch(requestUrl, {
    ...options,
    headers,
  });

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

    if (response.status === 401 && !window.location.pathname.endsWith('/pages/login.html')) {
      clearAuthToken();
      setRedirectAfterLogin(window.location.pathname + window.location.search);
      window.location.href = '/pages/login.html';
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
              <div class="notification-category">${(item.category || 'info').toUpperCase()}</div>
              <div class="notification-title">${(item.title || 'Kitchen update').replace(/[<>]/g, '')}</div>
              <div class="notification-message">${(item.message || '').replace(/[<>]/g, '')}</div>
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
  const path = window.location.pathname;
  const isLoginPage = path.endsWith('/pages/login.html');
  const isProtectedPage = path.startsWith('/pages/') && !isLoginPage;

  if (isProtectedPage && !getAuthToken()) {
    setRedirectAfterLogin(path + window.location.search);
    window.location.href = '/pages/login.html';
    return;
  }

  wireNotificationBell();
});

window.api = { apiRequest, getAuthToken, setAuthToken, clearAuthToken, logoutCurrentUser, setRedirectAfterLogin, getRedirectAfterLogin };
window.ui = { showToast, sanitizeUserError };
