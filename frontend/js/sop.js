document.addEventListener('DOMContentLoaded', async () => {
  const form = document.querySelector('#dishForm');
  const listRoot = document.querySelector('#dishList');
  const status = document.querySelector('#sopStatus');
  const ingredientTableBody = document.querySelector('#ingredientTableBody');
  let ingredientCatalog = [];

  const setStatus = (message, variant = 'info') => {
    if (!status) return;
    status.textContent = message;
    status.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
    if (!message) {
      status.classList.add('d-none');
    }
  };

  function ensureIngredientRow(data = {}) {
    if (!ingredientTableBody) return null;
    const row = document.createElement('tr');
    row.className = 'ingredient-row';
    row.innerHTML = `
      <td>
        <div class="autocomplete-wrap">
          <input type="text" class="form-control ingredient-name-input" value="${(data.name || '').replace(/"/g, '&quot;')}" placeholder="Rice" autocomplete="off" />
          <div class="autocomplete-menu d-none"></div>
        </div>
      </td>
      <td><input type="text" class="form-control ingredient-id-input" value="${(data.ingredientId || '').replace(/"/g, '&quot;')}" placeholder="ING-001" /></td>
      <td><input type="number" class="form-control ingredient-qty-input" value="${data.quantity || ''}" min="0" step="0.01" placeholder="500" /></td>
      <td><input type="text" class="form-control ingredient-unit-input" value="${(data.unit || '').replace(/"/g, '&quot;')}" placeholder="g" /></td>
      <td><button type="button" class="btn btn-secondary btn-sm remove-ingredient-btn">Remove</button></td>
    `;

    row.querySelector('.remove-ingredient-btn').addEventListener('click', () => {
      row.remove();
    });

    const nameInput = row.querySelector('.ingredient-name-input');
    const idInput = row.querySelector('.ingredient-id-input');
    const unitInput = row.querySelector('.ingredient-unit-input');
    const menuEl = row.querySelector('.autocomplete-menu');

    const syncSuggestionFromCatalog = (value) => {
      const match = ingredientCatalog.find((item) => item.name.toLowerCase() === value.toLowerCase() || item.sku.toLowerCase() === value.toLowerCase());
      if (match) {
        idInput.value = match.sku || '';
        if (!unitInput.value.trim()) {
          unitInput.value = match.unit || '';
        }
      }
    };

    const applySuggestion = (suggestion) => {
      nameInput.value = suggestion.name || '';
      idInput.value = suggestion.sku || '';
      unitInput.value = suggestion.unit || '';
      menuEl.classList.add('d-none');
    };

    const updateSuggestions = () => {
      const term = nameInput.value.trim().toLowerCase();
      if (!term) {
        menuEl.classList.add('d-none');
        menuEl.innerHTML = '';
        return;
      }

      const matches = ingredientCatalog.filter((item) => {
        const haystack = `${item.name} ${item.sku}`.toLowerCase();
        return haystack.includes(term);
      }).slice(0, 8);

      if (!matches.length) {
        menuEl.classList.add('d-none');
        menuEl.innerHTML = '';
        return;
      }

      menuEl.innerHTML = matches.map((item) => `
        <button type="button" class="autocomplete-option" data-name="${item.name}" data-id="${item.sku}" data-unit="${item.unit}">
          <strong>${item.name}</strong>
          <small>${item.sku} • ${item.unit}</small>
        </button>
      `).join('');
      menuEl.classList.remove('d-none');

      menuEl.querySelectorAll('.autocomplete-option').forEach((option) => {
        option.addEventListener('click', () => applySuggestion({
          name: option.dataset.name,
          sku: option.dataset.id,
          unit: option.dataset.unit,
        }));
      });
    };

    nameInput.addEventListener('input', () => {
      syncSuggestionFromCatalog(nameInput.value.trim());
      updateSuggestions();
    });
    nameInput.addEventListener('blur', () => {
      window.setTimeout(() => menuEl.classList.add('d-none'), 130);
    });

    ingredientTableBody.appendChild(row);
    return row;
  }

  function loadIngredientCatalog() {
    return window.api.apiRequest('/inventory/stock').then((response) => {
      ingredientCatalog = response.items || [];
    }).catch(() => {
      ingredientCatalog = [];
    });
  }

  async function loadDishes() {
    if (!listRoot) return;
    listRoot.innerHTML = '<li class="list-group-item"><div class="loading-state">Loading SOP menu…</div></li>';

    try {
      const data = await window.api.apiRequest('/sop/dishes');
      const dishes = data.dishes || [];
      if (!dishes.length) {
        listRoot.innerHTML = '<li class="list-group-item"><div class="empty-state">No dishes have been created yet. Add the first recipe to start building the menu.</div></li>';
        return;
      }

      listRoot.innerHTML = dishes.map((dish) => `
        <li class="list-group-item d-flex justify-content-between align-items-center gap-2">
          <div>
            <strong>${dish.name}</strong>
            <div class="small text-muted">${dish.code} • ${dish.is_combo ? 'Combo' : 'Base dish'}</div>
          </div>
          <span class="status-badge ${dish.is_combo ? 'status-success' : 'status-secondary'}">${dish.is_combo ? 'Combo' : 'Base'}</span>
        </li>
      `).join('');
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to load SOP items. Please try again.');
      listRoot.innerHTML = `<li class="list-group-item"><div class="empty-state text-warning">${message}</div></li>`;
    }
  }

  if (ingredientTableBody) {
    ensureIngredientRow();
    const addIngredientButton = document.querySelector('#addIngredientRow');
    if (addIngredientButton) {
      addIngredientButton.addEventListener('click', () => ensureIngredientRow());
    }
  }

  if (form) {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const code = document.querySelector('#dishCode').value.trim();
      const name = document.querySelector('#dishName').value.trim();
      const description = document.querySelector('#dishDescription').value.trim();
      const isCombo = document.querySelector('#isCombo').checked;

      if (!code || !name) {
        setStatus('Dish code and name are required.', 'warning');
        return;
      }

      const rows = Array.from(document.querySelectorAll('.ingredient-row')).map((row) => {
        const nameInput = row.querySelector('.ingredient-name-input');
        const idInput = row.querySelector('.ingredient-id-input');
        const qtyInput = row.querySelector('.ingredient-qty-input');
        const unitInput = row.querySelector('.ingredient-unit-input');
        return {
          name: nameInput ? nameInput.value.trim() : '',
          ingredient_id: idInput ? idInput.value.trim() : '',
          quantity: qtyInput ? Number(qtyInput.value) : 0,
          unit: unitInput ? unitInput.value.trim() : '',
        };
      }).filter((row) => row.name || row.ingredient_id || row.quantity || row.unit);

      const hasEmptyRow = rows.some((row) => !row.name || !row.ingredient_id || !row.quantity || !row.quantity > 0 || !row.unit);
      if (hasEmptyRow && rows.length) {
        setStatus('Each ingredient row must include a name, ID, quantity, and unit.', 'warning');
        return;
      }

      const duplicateIds = rows.filter((row, index, source) => source.some((candidate, candidateIndex) => candidateIndex !== index && candidate.ingredient_id && candidate.ingredient_id === row.ingredient_id));
      if (duplicateIds.length) {
        setStatus('Ingredient IDs must be unique in the same dish BOM.', 'warning');
        return;
      }

      const payload = {
        code,
        name,
        description,
        is_combo: isCombo,
        ingredient_rows: rows,
      };

      const button = form.querySelector('button[type="submit"]');
      const originalText = button.textContent;
      button.disabled = true;
      button.classList.add('btn-spinner');
      button.textContent = '';

      try {
        const result = await window.api.apiRequest('/sop/dish', {
          method: 'POST',
          body: JSON.stringify({
            code: payload.code,
            name: payload.name,
            description: payload.description,
            is_combo: payload.is_combo,
          }),
        });
        setStatus(`Dish saved: ${result.name}`, 'success');
        window.ui.showToast('Dish saved', 'success');
        form.reset();
        if (ingredientTableBody) {
          ingredientTableBody.innerHTML = '';
          ensureIngredientRow();
        }
        await loadDishes();
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to save this dish. Please try again.');
        setStatus(message, 'danger');
        window.ui.showToast(message, 'error');
      } finally {
        button.disabled = false;
        button.classList.remove('btn-spinner');
        button.textContent = originalText;
      }
    });
  }

  await loadIngredientCatalog();
  await loadDishes();
});
