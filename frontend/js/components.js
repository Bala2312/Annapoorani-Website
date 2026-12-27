// Extend, never replace: api.js loads first and adds its own helpers here.
window.ui = Object.assign(window.ui || {}, {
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
    toast.setAttribute('role', variant === 'error' ? 'alert' : 'status');
    toast.style.cssText = `
      position: fixed;
      top: 20px;
      right: 20px;
      padding: 16px 24px;
      background: ${variant === 'success' ? '#1f7a4a' : variant === 'error' ? '#b4432f' : variant === 'warning' ? '#8a6a12' : '#04301a'};
      border-left: 4px solid #f1d65a;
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
});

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
    color: #56665b;
    font-size: 14px;
  }
  .empty-state {
    text-align: center;
    padding: 60px 20px;
    color: #56665b;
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
    customer: new Set(),
  };
  const allowed = rolePermissions[role] || new Set();
  // Kitchen pages are staff-only. The API already refuses customers; send them to their own orders instead of an empty shell.
  if (role === 'customer' && document.querySelector('.sidebar-nav')) {
    window.location.replace('/pages/my-orders.html');
    return;
  }
  // Only filter the kitchen sidebar; Bootstrap tabs also use .nav-link.
  const sidebarLinks = document.querySelectorAll('.sidebar-nav .nav-link');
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
  // Show the signed-in person instead of the static "Admin" placeholder.
  try {
    const profile = JSON.parse(localStorage.getItem('ck_user') || '{}');
    const displayName = String(profile.name || profile.username || '').trim();
    if (displayName) {
      const initials = displayName.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase() || 'AK';
      const roleLabel = profile.role ? String(profile.role).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()) : 'Kitchen Ops';
      document.querySelectorAll('.user-chip').forEach((chip) => {
        const avatar = chip.querySelector('.user-avatar');
        const nameEl = chip.querySelector('.user-avatar + div > div');
        const roleEl = chip.querySelector('.user-avatar + div > small');
        if (avatar) avatar.textContent = initials;
        if (nameEl) nameEl.textContent = displayName;
        if (roleEl) roleEl.textContent = roleLabel;
      });
      document.querySelectorAll('.profile-pill').forEach((pill) => {
        const badge = pill.querySelector('.profile-badge');
        if (!badge) return;
        badge.textContent = initials;
        pill.replaceChildren(badge, document.createTextNode(displayName));
      });
    }
  } catch (error) {
    // Keep the static placeholder when no profile is stored.
  }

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

// Bootstrap puts its dark backdrop on <body>. A modal nested inside the page layout
// ends up underneath that backdrop (the page looks frozen), so lift modals to <body>.
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.modal').forEach((modal) => {
    if (modal.parentElement !== document.body) document.body.appendChild(modal);
  });
});
