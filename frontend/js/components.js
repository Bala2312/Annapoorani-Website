window.ComponentHelpers = {
  showToast(message, variant = 'info') {
    const toast = document.createElement('div');
    toast.className = `alert alert-${variant} mt-3 mb-0`;
    toast.textContent = message;
    const container = document.querySelector('#toastContainer') || document.body;
    container.appendChild(toast);
    window.setTimeout(() => toast.remove(), 2600);
  },
  renderStatus(target, message, variant = 'info') {
    if (!target) return;
    target.textContent = message;
    target.className = `alert alert-${variant} mt-3`;
  },
};
