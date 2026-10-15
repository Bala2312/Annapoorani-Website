document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#settingsForm');
  const status = document.querySelector('#settingsStatus');
  const roleTable = document.querySelector('#roleSummary');
  const stockMasterLink = document.querySelector('#stockMasterLink');

  const store = JSON.parse(localStorage.getItem('ck_settings') || '{}');
  const reorderInput = document.querySelector('#reorderThreshold');
  const cutoffInput = document.querySelector('#breakfastCutoff');

  // Get current user role from localStorage
  const getCurrentUserRole = () => {
    const userJson = localStorage.getItem('ck_user');
    if (!userJson) return null;
    try {
      const user = JSON.parse(userJson);
      return user.role ? user.role.toLowerCase() : null;
    } catch (e) {
      return null;
    }
  };

  // Show/hide Stock Master link based on role
  const updateStockMasterVisibility = () => {
    if (!stockMasterLink) return;
    const userRole = getCurrentUserRole();
    // Only show Stock Master link for admin users
    if (userRole === 'admin') {
      stockMasterLink.style.display = '';
    } else {
      stockMasterLink.style.display = 'none';
    }
  };

  const setStatus = (message, variant = 'info') => {
    if (!status) return;
    status.textContent = message;
    status.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
    if (!message) {
      status.classList.add('d-none');
    }
  };

  if (reorderInput) {
    reorderInput.value = store.reorderThreshold || 5;
  }

  if (cutoffInput) {
    cutoffInput.value = store.breakfastCutoff || '10:30';
  }

  const roles = [
    { role: 'admin', scope: 'Global configuration, users, settings' },
    { role: 'manager', scope: 'Reports, SOP, oversight' },
    { role: 'chef', scope: 'Service plan, chef log, yield' },
    { role: 'staff', scope: 'Daily menu and orders' },
    { role: 'procurement', scope: 'Inventory and purchasing' },
    { role: 'scheduler', scope: 'AI/report scheduling' },
  ];

  if (roleTable) {
    roleTable.innerHTML = roles.map((entry) => `
      <tr>
        <td>${entry.role}</td>
        <td>${entry.scope}</td>
      </tr>
    `).join('');
  }

  if (form) {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const values = {
        reorderThreshold: Number(reorderInput.value),
        breakfastCutoff: cutoffInput.value,
      };

      localStorage.setItem('ck_settings', JSON.stringify(values));
      setStatus('Settings saved locally for this browser.', 'success');
      window.ui.showToast('Settings saved', 'success');
    });
  }

  // Initialize Stock Master visibility
  updateStockMasterVisibility();
});
