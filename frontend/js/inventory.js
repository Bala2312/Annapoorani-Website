document.addEventListener('DOMContentLoaded', async () => {
  const form = document.querySelector('#purchaseForm');
  const tableBody = document.querySelector('#inventoryTableBody');
  const status = document.querySelector('#inventoryStatus');
  const stockAlertsContainer = document.querySelector('#stockAlertsContainer');
  const submitButton = form ? form.querySelector('button[type="submit"]') : null;
  let ingredientCatalog = [];

  const ingredientNameInput = document.querySelector('#ingredientName');
  const ingredientCodeInput = document.querySelector('#ingredientCode');
  const unitInput = document.querySelector('#ingredientUnit');
  const suggestionBox = document.querySelector('#ingredientSuggestions');

  function setStatus(message, variant = 'info') {
    if (!status) return;
    status.textContent = message;
    status.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
    if (!message) {
      status.classList.add('d-none');
    }
  }

  function setTableLoading() {
    if (!tableBody) return;
    tableBody.innerHTML = '<tr><td colspan="5"><div class="loading-state">Loading inventory…</div></td></tr>';
  }

  function populateIngredientSuggestions() {
    if (!ingredientNameInput || !suggestionBox) return;
    const term = ingredientNameInput.value.trim().toLowerCase();
    if (!term) {
      suggestionBox.classList.add('d-none');
      suggestionBox.innerHTML = '';
      return;
    }

    const matches = ingredientCatalog.filter((item) => {
      const haystack = `${item.name} ${item.sku}`.toLowerCase();
      return haystack.includes(term);
    }).slice(0, 7);

    if (!matches.length) {
      suggestionBox.classList.add('d-none');
      suggestionBox.innerHTML = '';
      return;
    }

    suggestionBox.innerHTML = matches.map((item) => `
      <button type="button" class="autocomplete-option" data-name="${window.ui.escapeHtml(item.name)}" data-id="${window.ui.escapeHtml(item.sku)}" data-unit="${window.ui.escapeHtml(item.unit || 'kg')}">
        <strong>${window.ui.escapeHtml(item.name)}</strong>
        <small>${window.ui.escapeHtml(item.sku)} • ${window.ui.escapeHtml(item.unit || 'kg')}</small>
      </button>
    `).join('');
    suggestionBox.classList.remove('d-none');

    suggestionBox.querySelectorAll('.autocomplete-option').forEach((option) => {
      option.addEventListener('click', () => {
        ingredientNameInput.value = option.dataset.name;
        ingredientCodeInput.value = option.dataset.id;
        if (!unitInput.value.trim()) {
          unitInput.value = option.dataset.unit || 'kg';
        }
        suggestionBox.classList.add('d-none');
      });
    });
  }

  function bindIngredientAutocomplete() {
    if (!ingredientNameInput || !ingredientCodeInput) return;

    ingredientNameInput.addEventListener('input', () => {
      const matched = ingredientCatalog.find((item) => item.name.toLowerCase() === ingredientNameInput.value.trim().toLowerCase());
      if (matched) {
        ingredientCodeInput.value = matched.sku || '';
        if (!unitInput.value.trim()) unitInput.value = matched.unit || 'kg';
      } else if (ingredientCodeInput.value && ingredientNameInput.value.trim() && !ingredientNameInput.value.trim().toLowerCase().includes(' ' + ingredientCodeInput.value.toLowerCase())) {
        ingredientCodeInput.value = ingredientCodeInput.value.trim();
      }
      populateIngredientSuggestions();
    });

    ingredientNameInput.addEventListener('blur', () => {
      window.setTimeout(() => suggestionBox && suggestionBox.classList.add('d-none'), 140);
    });
  }

  async function loadInventory() {
    if (!tableBody) return;
    setTableLoading();
    try {
      const data = await window.api.apiRequest('/inventory/stock');
      const items = data.items || [];
      ingredientCatalog = items;

      if (!items.length) {
        tableBody.innerHTML = '<tr><td colspan="5"><div class="empty-state small">No inventory records available yet. Continue purchasing to build stock visibility.</div></td></tr>';
        if (stockAlertsContainer) {
          stockAlertsContainer.classList.add('d-none');
          stockAlertsContainer.innerHTML = 'No stock alerts at this time.';
        }
        return;
      }

      tableBody.innerHTML = items.map((item) => `
        <tr>
          <td>${window.ui.escapeHtml(item.name)}</td>
          <td>${window.ui.escapeHtml(item.sku || 'N/A')}</td>
          <td>${Number(item.on_hand).toFixed(2)} ${window.ui.escapeHtml(item.unit || '')}</td>
          <td>${Number(item.reorder_level).toFixed(2)} ${window.ui.escapeHtml(item.unit || '')}</td>
          <td><span class="status-badge ${item.status === 'low' ? 'status-warning' : 'status-success'}">${item.status === 'low' ? 'Low' : 'Healthy'}</span></td>
        </tr>
      `).join('');

      // Update stock alerts
      if (stockAlertsContainer) {
        const lowStockItems = items.filter(item => item.status === 'low');
        if (lowStockItems.length) {
          stockAlertsContainer.classList.remove('d-none');
          stockAlertsContainer.innerHTML = `
            <strong>Stock Alerts:</strong>
            <ul class="mb-0 list-inline">
              ${lowStockItems.map(item => `<li class="list-inline-item me-2">${window.ui.escapeHtml(item.name)} (${Number(item.on_hand).toFixed(2)} ${window.ui.escapeHtml(item.unit || '')})</li>`).join('')}
            </ul>
          `;
        } else {
          stockAlertsContainer.classList.add('d-none');
          stockAlertsContainer.innerHTML = 'No stock alerts at this time.';
        }
      }
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to load inventory. Please try again.');
      tableBody.innerHTML = `<tr><td colspan="5"><div class="empty-state small text-warning">${window.ui.escapeHtml(message)}</div></td></tr>`;
      if (stockAlertsContainer) {
        stockAlertsContainer.classList.add('d-none');
        stockAlertsContainer.innerHTML = 'Unable to load stock alerts.';
      }
    }
  }

  if (form) {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const ingredientName = ingredientNameInput ? ingredientNameInput.value.trim() : '';
      const ingredientCode = ingredientCodeInput ? ingredientCodeInput.value.trim() : '';
      const quantity = Number(document.querySelector('#quantity').value);
      const unitCost = Number(document.querySelector('#unitCost').value);
      const supplier = document.querySelector('#supplier').value.trim() || 'Local supplier';
      const unit = unitInput ? unitInput.value.trim() || 'kg' : 'kg';

      if (!ingredientName || !ingredientCode) {
        setStatus('Please provide an ingredient name and ID before buying stock.', 'warning');
        return;
      }
      if (!quantity || quantity <= 0) {
        setStatus('Please enter a valid purchase quantity.', 'warning');
        return;
      }
      if (unitCost < 0) {
        setStatus('Cost per unit cannot be negative.', 'warning');
        return;
      }

      const submitText = submitButton.textContent;
      submitButton.disabled = true;
      submitButton.classList.add('btn-spinner');
      submitButton.textContent = '';
      setStatus('Recording purchase…', 'info');

      const payload = {
        ingredient_code: ingredientCode,
        ingredient_name: ingredientName,
        quantity,
        unit_cost: unitCost,
        supplier,
        unit,
        reorder_threshold: 0,
      };

      try {
        const result = await window.api.apiRequest('/inventory/purchase', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        const message = result && result.message ? result.message : 'Purchase recorded.';
        setStatus(`${message} — new stock: ${Number(result.new_stock).toFixed(2)}`, 'success');
        window.ui.showToast('Purchase recorded', 'success');
        form.reset();
        if (ingredientCodeInput) ingredientCodeInput.value = '';
        if (unitInput) unitInput.value = 'kg';
        await loadInventory();
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to record purchase. Please try again.');
        setStatus(message, 'danger');
        window.ui.showToast(message, 'error');
      } finally {
        submitButton.disabled = false;
        submitButton.classList.remove('btn-spinner');
        submitButton.textContent = submitText;
      }
    });
  }

  bindIngredientAutocomplete();
  await loadInventory();
});