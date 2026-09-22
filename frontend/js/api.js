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
  if (status === 404 || lower.includes('not found') || lower.includes('failed to fetch')) {
    return 'The requested kitchen data could not be found.';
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

  const response = await fetch(`${API_BASE_URL}${path}`, {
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
    console.error('[API]', path, response.status, detail);
    throw new Error(message);
  }

  return payload;
}

window.api = { apiRequest, getAuthToken, setAuthToken, clearAuthToken };
window.ui = { showToast, sanitizeUserError };
