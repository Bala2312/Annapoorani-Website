document.addEventListener('DOMContentLoaded', async () => {
  const tableBody = document.querySelector('#stockTableBody');
  const editStockForm = document.querySelector('#editStockForm');
  const editStockStatus = document.querySelector('#editStockStatus');
  const editStockId = document.querySelector('#editStockId');
  const editStockName = document.querySelector('#editStockName');
  const editStockCategory = document.querySelector('#editStockCategory');
  const editStockUnit = document.querySelector('#editStockUnit');
  const editMarketCommodity = document.querySelector('#editMarketCommodity');
  const editIsActive = document.querySelector('#editIsActive');
  const editStockSaveBtn = document.querySelector('#editStockSaveBtn');

  let editingStockCode = null; // the code of the item being edited
  let allStockItems = []; // cache for search/filter

  const setStatus = (message, variant = 'info') => {
    if (!editStockStatus) return;
    editStockStatus.textContent = message;
    editStockStatus.className = `alert alert-${variant} mt-2 ${message ? '' : 'd-none'}`;
  };

  const loadStockItems = async () => {
    try {
      const resp = await window.api.apiRequest('/api/stock-master/');
      allStockItems = resp || [];
      renderTable(allStockItems);
    } catch (error) {
      tableBody.innerHTML = `<tr><td colspan="7" class="text-center text-danger">${window.ui.escapeHtml(window.ui.sanitizeUserError(error, 'Unable to load stock items'))}</td></tr>`;
    }
  };

  const renderTable = (items) => {
    if (!items || items.length === 0) {
      tableBody.innerHTML = '<tr><td colspan="7" class="text-center">No stock items found</td></tr>';
      return;
    }
    tableBody.innerHTML = items.map(item => {
      const activeBadge = item.is_active
        ? '<span class="badge bg-success">Yes</span>'
        : '<span class="badge bg-danger">No</span>';
      return `
        <tr data-code="${window.ui.escapeHtml(item.code)}">
          <td>${window.ui.escapeHtml(item.code)}</td>
          <td>${window.ui.escapeHtml(item.name)}</td>
          <td>${window.ui.escapeHtml(item.category)}</td>
          <td>${window.ui.escapeHtml(item.unit)}</td>
          <td>${window.ui.escapeHtml(item.market_commodity || '')}</td>
          <td>${activeBadge}</td>
          <td>
            <button type="button" class="btn btn-sm btn-outline-primary me-1 edit-btn">Edit</button>
          </td>
        </tr>
      `;
    }).join('');

    // attach edit event listeners
    document.querySelectorAll('.edit-btn').forEach(btn => {
      btn.addEventListener('click', async (e) => {
        const row = e.target.closest('tr');
        const code = row.dataset.code;
        const item = allStockItems.find(i => i.code === code);
        if (!item) return;
        editingStockCode = item.code;
        editStockId.value = item.code;
        editStockName.value = item.name;
        editStockCategory.value = item.category;
        editStockUnit.value = item.unit;
        editMarketCommodity.value = item.market_commodity || '';
        editIsActive.checked = item.is_active;
        editStockStatus.classList.add('d-none');
        const modal = new bootstrap.Modal(document.querySelector('#editStockModal'));
        modal.show();
      });
    });
  };

  // Handle form submission (edit)
  editStockForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const newCode = editStockId.value.trim();
    const newName = editStockName.value.trim();
    const newCategory = editStockCategory.value.trim();
    const newUnit = editStockUnit.value.trim();
    const newMarketCommodity = editMarketCommodity.value.trim();
    const newActive = editIsActive.checked;

    if (!newCode || !newName || !newCategory || !newUnit) {
      setStatus('All fields are required.', 'danger');
      return;
    }

    // If code is being changed, check for duplicate via backend (we'll let the API handle it, but we can do a quick client-side check against current list)
    if (newCode !== editingStockCode) {
      const exists = allStockItems.some(i => i.code === newCode);
      if (exists) {
        setStatus('Stock ID already exists. Please use a different ID.', 'danger');
        return;
      }
    }

    editStockSaveBtn.disabled = true;
    editStockSaveBtn.textContent = 'Saving…';

    try {
      const payload = {
        code: newCode,
        name: newName,
        category: newCategory,
        unit: newUnit,
        market_commodity: newMarketCommodity,
        is_active: newActive
      };
      await window.api.apiRequest(`/api/stock-master/${encodeURIComponent(editingStockCode)}`, {
        method: 'PUT',
        body: JSON.stringify(payload)
      });
      // success
      const modal = bootstrap.Modal.getInstance(document.querySelector('#editStockModal'));
      modal.hide();
      window.ui.showToast('Stock item updated successfully.', 'success');
      // reload list
      await loadStockItems();
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Failed to update stock item.');
      setStatus(message, 'danger');
      window.ui.showToast(message, 'error');
    } finally {
      editStockSaveBtn.disabled = false;
      editStockSaveBtn.textContent = 'Save changes';
    }
  });

  // Initial load
  await loadStockItems();
});
