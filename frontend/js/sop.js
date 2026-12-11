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
  const isComboCheckbox = document.querySelector('#isCombo');
  const dishImageInput = document.querySelector('#dishImage');
  const dishImagePreview = document.querySelector('#dishImagePreview');
  let ingredientCatalog = [];
  let dishCatalog = [];
  let editingDishId = null; // Track the dish being edited

  if (dishImageInput && dishImagePreview) {
    dishImageInput.addEventListener('change', () => {
      const file = dishImageInput.files && dishImageInput.files[0];
      if (!file) {
        dishImagePreview.src = '';
        dishImagePreview.classList.add('d-none');
        return;
      }
      if (file.size > 5 * 1024 * 1024) {
        dishImageInput.value = '';
        setStatus('The dish photo must be 5 MB or smaller.', 'warning');
        return;
      }
      dishImagePreview.src = URL.createObjectURL(file);
      dishImagePreview.classList.remove('d-none');
    });
  }

  const setStatus = (message, variant = 'info') => {
    if (!status) return;
    status.textContent = message;
    status.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
    if (!message) {
      status.classList.add('d-none');
    }
  };

  function escapeHtml(value = '') {
    return String(value).replace(/[&<>"']/g, (character) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    })[character]);
  }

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
          <input type="text" class="form-control ingredient-name-input" value="${escapeHtml(data.name ?? '')}" placeholder="${isComboCheckbox.checked ? 'Dish component' : 'Rice'}" autocomplete="off" />
          <div class="autocomplete-menu d-none"></div>
        </div>
      </td>
      <td><input type="text" class="form-control ingredient-id-input" value="${escapeHtml(data.ingredientId ?? '')}" placeholder="${isComboCheckbox.checked ? 'DISH-001' : 'ING-001'}" /></td>
      <td><input type="number" class="form-control ingredient-qty-input" value="${escapeHtml(data.quantity ?? '')}" min="0" step="0.01" placeholder="500" /></td>
      <td><input type="text" class="form-control ingredient-unit-input" value="${escapeHtml(data.unit ?? '')}" placeholder="${isComboCheckbox.checked ? 'dish' : 'g'}" /></td>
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
      const catalog = isComboCheckbox.checked ? dishCatalog : ingredientCatalog;
      const match = catalog.find((item) => {
        const code = item.sku || item.code || '';
        return item.name.toLowerCase() === value.toLowerCase() || code.toLowerCase() === value.toLowerCase();
      });
      if (match) {
        idInput.value = match.sku || match.code || '';
        if (!unitInput.value.trim()) {
          unitInput.value = match.unit || (isComboCheckbox.checked ? 'dish' : '');
        }
      }
    };

    const applySuggestion = (suggestion) => {
      nameInput.value = suggestion.name || '';
      idInput.value = suggestion.code || suggestion.sku || '';
      unitInput.value = suggestion.unit || (isComboCheckbox.checked ? 'dish' : '');
      menuEl.classList.add('d-none');
    };

    const updateSuggestions = () => {
      const term = nameInput.value.trim().toLowerCase();
      if (!term) {
        menuEl.classList.add('d-none');
        menuEl.innerHTML = '';
        return;
      }

      const catalog = isComboCheckbox.checked ? dishCatalog : ingredientCatalog;
      const matches = catalog.filter((item) => {
        const haystack = `${item.name} ${item.sku || item.code || ''}`.toLowerCase();
        return haystack.includes(term);
      }).slice(0, 8);

      if (!matches.length) {
        menuEl.classList.add('d-none');
        menuEl.innerHTML = '';
        return;
      }

      menuEl.innerHTML = matches.map((item) => `
        <button type="button" class="autocomplete-option" data-name="${escapeHtml(item.name)}" data-id="${escapeHtml(item.sku || item.code || '')}" data-unit="${escapeHtml(item.unit || (isComboCheckbox.checked ? 'dish' : ''))}">
          <strong>${escapeHtml(item.name)}</strong>
          <small>${escapeHtml(item.sku || item.code || '')} • ${escapeHtml(item.unit || (isComboCheckbox.checked ? 'dish' : ''))}</small>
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
    }).catch((error) => {
      ingredientCatalog = [];
      setStatus(window.ui.sanitizeUserError(error, 'Unable to load the ingredient catalog.'), 'warning');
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

      dishCatalog = dishes;
      listRoot.innerHTML = dishes.map((dish) => {
        const comboIndicator = dish.is_combo ? '<span class="badge bg-success">Combo</span>' : '<span class="badge bg-secondary">Base</span>';
        return `
          <li class="list-group-item d-flex justify-content-between align-items-center gap-2">
            <div>
              <strong>${escapeHtml(dish.name)}</strong>
              <div class="small text-muted">${escapeHtml(dish.code)} • ${dish.is_combo ? 'Combo' : 'Base dish'}</div>
            </div>
            ${comboIndicator}
            <button class="btn btn-sm btn-outline-primary edit-dish-btn" data-dish-id="${Number(dish.id)}">Edit</button>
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
      listRoot.innerHTML = `<li class="list-group-item"><div class="empty-state text-warning">${escapeHtml(message)}</div></li>`;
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
      document.querySelector('#dishMenuLabel').value = dish.menu_label || '';
      document.querySelector('#isCombo').checked = dish.is_combo;
      if (dishImageInput) dishImageInput.value = '';
      if (dishImagePreview) {
        if (dish.image_url) {
          dishImagePreview.src = dish.image_url;
          dishImagePreview.classList.remove('d-none');
        } else {
          dishImagePreview.src = '';
          dishImagePreview.classList.add('d-none');
        }
      }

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
            const ingredient = dish.is_combo
              ? dishCatalog.find(item => item.id === row.ingredient_id)
              : ingredientCatalog.find(item => item.id === row.ingredient_id);
            ensureIngredientRow({
              name: ingredient ? ingredient.name : '',
              ingredientId: ingredient ? (ingredient.sku || ingredient.code) : '',
              quantity: row.quantity,
              unit: ingredient ? (ingredient.unit || (dish.is_combo ? 'dish' : '')) : ''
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
    if (dishImagePreview) {
      dishImagePreview.src = '';
      dishImagePreview.classList.add('d-none');
    }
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
  if (isComboCheckbox && comboHelper) {
    isComboCheckbox.addEventListener('change', () => {
      const hasValues = Array.from(ingredientTableBody.querySelectorAll('input'))
        .some((input) => input.value.trim());
      if (hasValues && !window.confirm('Changing the SOP type clears these rows. Continue?')) {
        isComboCheckbox.checked = !isComboCheckbox.checked;
        return;
      }
      if (ingredientTableBody) {
        ingredientTableBody.innerHTML = '';
        ensureIngredientRow();
      }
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
      const menuLabel = document.querySelector('#dishMenuLabel').value.trim();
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
          const catalog = isCombo ? dishCatalog : ingredientCatalog;
          const matched = catalog.find(item => (item.sku || item.code || '').toLowerCase() === sku.toLowerCase());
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
      });

      const hasEmptyRow = rows.some((row) => !row.name || row.ingredient_id === null || !Number.isFinite(row.quantity) || row.quantity <= 0 || !row.unit);
      if (!rows.length || hasEmptyRow) {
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
        menu_label: menuLabel,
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

        const selectedImage = dishImageInput && dishImageInput.files && dishImageInput.files[0];
        if (selectedImage) {
          const imageData = new FormData();
          imageData.append('file', selectedImage);
          await window.api.apiRequest(`/sop/dish/${result.dish_id}/image`, {
            method: 'POST',
            body: imageData,
          });
          window.ui.showToast('Dish photo uploaded', 'success');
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