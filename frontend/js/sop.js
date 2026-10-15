document.addEventListener('DOMContentLoaded', async () => {
  const form = document.querySelector('#dishForm');
  const listRoot = document.querySelector('#dishList');
  const status = document.querySelector('#sopStatus');
  const ingredientTableBody = document.querySelector('#ingredientTableBody');
  const ingredientCountEl = document.querySelector('#ingredientCount');
  const addIngredientButton = document.querySelector('#addIngredientRow');
  const clearIngredientsButton = document.querySelector('#clearIngredients');
  const resetFormButton = document.querySelector('#resetForm');
  const comboHelper = document.querySelector('#comboHelper');
  let ingredientCatalog = [];
  let editingDishId = null; // Track the dish being edited

  const setStatus = (message, variant = 'info') => {
    if (!status) return;
    status.textContent = message;
    status.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
    if (!message) {
      status.classList.add('d-none');
    }
  };

  function updateIngredientCount() {
    if (!ingredientTableBody || !ingredientCountEl) return;
    const count = ingredientTableBody.querySelectorAll('.ingredient-row').length;
    ingredientCountEl.textContent = `${count} ${count === 1 ? 'ingredient' : 'ingredients'}`;
  }

  function ensureIngredientRow(data = {}) {
    if (!ingredientTableBody) return null;
    const row = document.createElement('tr');
    row.className = 'ingredient-row';
    row.innerHTML = `
      <td>
        <div class="autocomplete-wrap">
          <input type="text" class="form-control ingredient-name-input" value="${String(data.name ?? '').replace(/"/g, '&quot;')}" placeholder="Rice" autocomplete="off" />
          <div class="autocomplete-menu d-none"></div>
        </div>
      </td>
      <td><input type="text" class="form-control ingredient-id-input" value="${String(data.ingredientId ?? '').replace(/"/g, '&quot;')}" placeholder="ING-001" /></td>
      <td><input type="number" class="form-control ingredient-qty-input" value="${String(data.quantity ?? '').replace(/"/g, '&quot;')}" min="0" step="0.01" placeholder="500" /></td>
      <td><input type="text" class="form-control ingredient-unit-input" value="${String(data.unit ?? '').replace(/"/g, '&quot;')}" placeholder="g" /></td>
      <td><button type="button" class="btn btn-secondary btn-sm remove-ingredient-btn">Remove</button></td>
    `;

    row.querySelector('.remove-ingredient-btn').addEventListener('click', () => {
      row.remove();
      updateIngredientCount();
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
    updateIngredientCount();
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

      listRoot.innerHTML = dishes.map((dish) => {
        const comboIndicator = dish.is_combo ? '<span class="badge bg-success">Combo</span>' : '<span class="badge bg-secondary">Base</span>';
        return `
          <li class="list-group-item d-flex justify-content-between align-items-center gap-2">
            <div>
              <strong>${dish.name}</strong>
              <div class="small text-muted">${dish.code} • ${dish.is_combo ? 'Combo' : 'Base dish'}</div>
            </div>
            ${comboIndicator}
            <button class="btn btn-sm btn-outline-primary edit-dish-btn" data-dish-id="${dish.id}">Edit</button>
          </li>
        `;
      }).join('');

      // Add event listeners to edit buttons
      document.querySelectorAll('.edit-dish-btn').forEach(btn => {
        btn.addEventListener('click', async (e) => {
          const dishId = e.target.dataset.dishId;
          await editDish(dishId);
        });
      });
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to load SOP items. Please try again.');
      listRoot.innerHTML = `<li class="list-group-item"><div class="empty-state text-warning">${message}</div></li>`;
    }
  }

  async function editDish(dishId) {
    try {
      editingDishId = dishId;
      const dish = await window.api.apiRequest(`/sop/dish/${dishId}`);

      // Populate form
      document.querySelector('#dishCode').value = dish.code;
      document.querySelector('#dishName').value = dish.name;
      document.querySelector('#dishDescription').value = dish.description;
      document.querySelector('#isCombo').checked = dish.is_combo;

      // Update combo helper text based on combo status
      if (comboHelper) {
        comboHelper.textContent = dish.is_combo ? 'This dish combines multiple items' : 'Select if this dish combines multiple items';
        comboHelper.className = dish.is_combo ? 'form-text text-success' : 'form-text text-muted';
      }

      // Clear and populate ingredient table
      if (ingredientTableBody) {
        ingredientTableBody.innerHTML = '';
        if (dish.ingredient_rows && dish.ingredient_rows.length) {
          dish.ingredient_rows.forEach(row => {
            // We need to get the ingredient from the catalog by its database ID
            const ingredient = ingredientCatalog.find(item => item.id === row.ingredient_id);
            ensureIngredientRow({
              name: ingredient ? ingredient.name : '',
              ingredientId: ingredient ? ingredient.sku : '', // Store SKU in the input
              quantity: row.quantity,
              unit: ingredient ? ingredient.unit : '' // Use unit from catalog if available
            });
          });
        } else {
          ensureIngredientRow(); // Add an empty row
        }
      }

      // Update form title and button
      const submitButton = form.querySelector('button[type="submit"]');
      submitButton.textContent = 'Update dish';
      // Optionally, you could change the form header or add a visual indicator

      // Scroll to form
      form.scrollIntoView({ behavior: 'smooth' });
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to load dish for editing.');
      setStatus(message, 'danger');
      window.ui.showToast(message, 'error');
    }
  }

  function resetForm() {
    editingDishId = null;
    form.reset();
    if (ingredientTableBody) {
      ingredientTableBody.innerHTML = '';
      ensureIngredientRow();
    }
    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.textContent = 'Save dish';
    updateIngredientCount();

    // Reset combo helper text
    if (comboHelper) {
      comboHelper.textContent = 'Select if this dish combines multiple items';
      comboHelper.className = 'form-text text-muted';
    }
  }

  if (ingredientTableBody) {
    ensureIngredientRow();
    updateIngredientCount();

    if (addIngredientButton) {
      addIngredientButton.addEventListener('click', () => {
        ensureIngredientRow();
        updateIngredientCount();
      });
    }

    if (clearIngredientsButton) {
      clearIngredientsButton.addEventListener('click', () => {
        if (ingredientTableBody) {
          ingredientTableBody.innerHTML = '';
          ensureIngredientRow();
          updateIngredientCount();
        }
      });
    }
  }

  if (resetFormButton) {
    resetFormButton.addEventListener('click', resetForm);
  }

  // Handle combo checkbox changes
  const isComboCheckbox = document.querySelector('#isCombo');
  if (isComboCheckbox && comboHelper) {
    isComboCheckbox.addEventListener('change', () => {
      if (isComboCheckbox.checked) {
        comboHelper.textContent = 'This dish combines multiple items';
        comboHelper.className = 'form-text text-success';
      } else {
        comboHelper.textContent = 'Select if this dish combines multiple items';
        comboHelper.className = 'form-text text-muted';
      }
    });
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
        let ingredientId = null;
        if (idInput && idInput.value.trim()) {
          const sku = idInput.value.trim();
          const matched = ingredientCatalog.find(item => item.sku.toLowerCase() === sku.toLowerCase());
          if (matched) {
            ingredientId = matched.id;
          }
        }
        return {
          name: nameInput ? nameInput.value.trim() : '',
          ingredient_id: ingredientId,
          quantity: qtyInput ? Number(qtyInput.value) : 0,
          unit: unitInput ? unitInput.value.trim() : '',
        };
      }).filter((row) => row.name && row.ingredient_id !== null && row.quantity > 0 && row.unit);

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
        let result;
        if (editingDishId !== null) {
          // Update existing dish
          result = await window.api.apiRequest(`/sop/dish/${editingDishId}`, {
            method: 'PUT',
            body: JSON.stringify(payload),
          });
          setStatus(`Dish updated: ${result.name}`, 'success');
          window.ui.showToast('Dish updated', 'success');
        } else {
          // Create new dish
          result = await window.api.apiRequest('/sop/dish', {
            method: 'POST',
            body: JSON.stringify(payload),
          });
          setStatus(`Dish saved: ${result.name}`, 'success');
          window.ui.showToast('Dish saved', 'success');
        }

        resetForm();
        if (ingredientTableBody) {
          ingredientTableBody.innerHTML = '';
          ensureIngredientRow();
          updateIngredientCount();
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