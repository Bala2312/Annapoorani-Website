window.ui = {
  escapeHtml(value = '') {
    return String(value ?? '').replace(/[&<>"']/g, (character) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    })[character]);
  },

  showToast(message, variant = 'info') {
    const toast = document.createElement('div');
    toast.className = `toast-notification toast-${variant}`;
    toast.textContent = message;
    toast.style.cssText = `
      position: fixed;
      top: 20px;
      right: 20px;
      padding: 16px 24px;
      background: ${variant === 'success' ? '#2e7a5d' : variant === 'error' ? '#b64d3b' : '#173f34'};
      color: white;
      border-radius: 8px;
      box-shadow: 0 4px 12px rgba(0,0,0,0.15);
      z-index: 9999;
      animation: slideIn 0.3s ease;
      max-width: 400px;
      font-size: 14px;
    `;
    document.body.appendChild(toast);
    setTimeout(() => {
      toast.style.animation = 'slideOut 0.3s ease';
      setTimeout(() => toast.remove(), 300);
    }, 3000);
  },

  sanitizeUserError(error, fallback = 'An error occurred') {
    if (!error) return fallback;
    if (typeof error === 'string') return error;
    if (error.detail) return error.detail;
    if (error.message) return error.message;
    return fallback;
  },

  showLoading(element) {
    if (!element) return;
    element.innerHTML = '<div class="loading-state">Loading...</div>';
  },

  showEmpty(element, message) {
    if (!element) return;
    const emptyState = document.createElement('div');
    emptyState.className = 'empty-state';
    emptyState.textContent = message;
    element.replaceChildren(emptyState);
  }
};

const style = document.createElement('style');
style.textContent = `
  @keyframes slideIn {
    from { transform: translateX(400px); opacity: 0; }
    to { transform: translateX(0); opacity: 1; }
  }
  @keyframes slideOut {
    from { transform: translateX(0); opacity: 1; }
    to { transform: translateX(400px); opacity: 0; }
  }
  .loading-state {
    text-align: center;
    padding: 40px 20px;
    color: #64716a;
    font-size: 14px;
  }
  .empty-state {
    text-align: center;
    padding: 60px 20px;
    color: #64716a;
    font-size: 15px;
    line-height: 1.6;
  }
  .status-badge {
    display: inline-block;
    padding: 4px 12px;
    border-radius: 12px;
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
  }
  .status-success { background: #2e7a5d; color: white; }
  .status-danger { background: #b64d3b; color: white; }
  .status-warning { background: #b7782d; color: white; }
  .status-info { background: #4a7c9e; color: white; }
  .status-secondary { background: #64716a; color: white; }
`;
document.head.appendChild(style);

document.addEventListener('DOMContentLoaded', () => {
  let role = '';
  try {
    role = String(JSON.parse(localStorage.getItem('ck_user') || '{}').role || '').toLowerCase();
  } catch (error) {
    role = '';
  }
  const rolePermissions = {
    admin: new Set(['*']),
    manager: new Set(['dashboard','inventory','purchases','sop','menu','orders','production','chef_log','reconciliation','reports','settings','stock_master','contact','notifications','tickets']),
    staff: new Set(['dashboard','menu','orders','notifications']),
    chef: new Set(['dashboard','chef_log','production','reports','menu','orders','notifications']),
    customer: new Set(['menu','orders','notifications']),
  };
  const allowed = rolePermissions[role] || new Set();
  const sidebarLinks = document.querySelectorAll('.nav-link');
  sidebarLinks.forEach((link) => {
    const href = String(link.getAttribute('href') || '');
    const permission = href.includes('stock-master') ? 'stock_master'
      : href.includes('settings') ? 'settings'
      : href.includes('policies') ? 'settings'
      : href.includes('prices') ? 'settings'
      : href.includes('sales') ? 'orders'
      : href.includes('tickets') ? 'tickets'
      : href.includes('inventory') ? 'inventory'
      : href.includes('sop') ? 'sop'
      : href.includes('orders') ? 'orders'
      : href.includes('production') ? 'production'
      : href.includes('chef-log') ? 'chef_log'
      : href.includes('reconciliation') ? 'reconciliation'
      : href.includes('reports') ? 'reports'
      : href.includes('dashboard') ? 'dashboard'
      : '';
    if (permission && !allowed.has('*') && !allowed.has(permission)) link.style.display = 'none';
  });
  const topbarActions = document.querySelector('.topbar-actions');
  if (!topbarActions || document.getElementById('logoutButton')) return;

  const logoutButton = document.createElement('button');
  logoutButton.id = 'logoutButton';
  logoutButton.type = 'button';
  logoutButton.className = 'btn btn-ghost btn-sm';
  logoutButton.textContent = 'Logout';
  logoutButton.setAttribute('aria-label', 'Log out');
  logoutButton.addEventListener('click', () => {
    window.api.logoutCurrentUser();
  });

  topbarActions.appendChild(logoutButton);
});

window.ComponentHelpers = window.ui;
