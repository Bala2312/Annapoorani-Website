document.addEventListener('DOMContentLoaded', async () => {
  const dishSelect = document.querySelector('#dishSelect');
  const orderQuantityInput = document.querySelector('#orderQuantity');
  const customerNameInput = document.querySelector('#customerName');
  const orderNotesInput = document.querySelector('#orderNotes');
  const serviceMetaEl = document.querySelector('#serviceMeta');
  const orderListEl = document.querySelector('#orderList');
  const ingredientPredictionEl = document.querySelector('#ingredientPrediction');
  const orderStatusEl = document.querySelector('#orderStatus');
  const lockOrdersBtn = document.querySelector('#lockOrders');
  const unlockOrdersBtn = document.querySelector('#unlockOrders');
  const predictIngredientsBtn = document.querySelector('#predictIngredients');
  const addToOrderBtn = document.querySelector('#addToOrder');
  const orderForm = document.querySelector('#orderForm');

  let activeMenu = null;
  let draftOrder = null; // Stores items before creating order
  let lastLoadedOrders = []; // Cache of last loaded backend orders

  async function loadDishes() {
    try {
      const dishesData = await window.api.apiRequest('/sop/dishes');
      const dishes = dishesData.dishes || [];
      dishSelect.innerHTML = dishes.map(dish =>
        `<option value="${dish.id}">${dish.name} (${dish.code}${dish.is_combo ? ' [Combo]' : ''})</option>`
      ).join('');
    } catch (error) {
      dishSelect.innerHTML = '<option value="">Failed to load dishes</option>';
    }
  }

  async function loadOrders() {
    try {
      const menuData = await window.api.apiRequest('/menu/today');
      const menus = menuData.menu || [];

      if (!menus.length) {
        serviceMetaEl.textContent = 'No active menu for today';
        orderListEl.innerHTML = '<li class="list-group-item">No orders</li>';
        ingredientPredictionEl.innerHTML = '';
        lastLoadedOrders = [];
        return;
      }

      activeMenu = menus[0];
      serviceMetaEl.textContent = `Service: ${activeMenu.meal_service} | Date: ${activeMenu.service_date}`;

      const ordersData = await window.api.apiRequest(`/orders/service/${activeMenu.menu_id}`);
      const orders = ordersData.orders || [];
      lastLoadedOrders = orders; // Cache the orders

      // Combine backend orders with draft items for display
      const displayOrders = [...orders];
      if (draftOrder && draftOrder.items.length) {
        // Add draft items as a pseudo-order for display
        displayOrders.unshift({
          id: 'draft',
          customer_name: draftOrder.customer_name || 'Walk-in',
          notes: draftOrder.notes,
          items: draftOrder.items.map(item => ({
            dish_id: item.dish_id,
            quantity: item.quantity,
            notes: item.notes || ''
          })),
          status: 'Draft',
          placed_at: new Date().toISOString()
        });
      }

      if (!displayOrders.length) {
        orderListEl.innerHTML = '<li class="list-group-item">No orders yet for this service</li>';
        ingredientPredictionEl.innerHTML = '';
        return;
      }

      // Show orders (including draft pseudo-order)
      orderListEl.innerHTML = displayOrders.map(order => {
        // Handle draft pseudo-order differently
        if (order.id === 'draft') {
          return `
            <li class="list-group-item d-flex justify-content-between align-items-center border-0">
              <div>
                <div><strong>Customer:</strong> ${order.customer_name || 'Guest'}</div>
                <div class="text-muted">
                  ${order.items?.map(item =>
                    `${item.quantity}x Dish ID:${item.dish_id}`
                  ).join(', ') || 'N/A'}
                </div>
                <small class="text-muted">Status: Draft | Just now</small>
              </div>
              <span class="badge bg-info">Draft</span>
            </li>
          `;
        }

        // Regular order from backend
        return `
          <li class="list-group-item d-flex justify-content-between align-items-center">
            <div>
              <div><strong>Customer:</strong> ${order.customer_name || 'Guest'}</div>
              <div class="text-muted">
                ${order.items?.map(item =>
                  `${item.quantity}x Dish ID:${item.dish_id}`
                ).join(', ') || 'N/A'}
              </div>
              <small class="text-muted">Status: ${order.status} | ${new Date(order.placed_at).toLocaleString()}</small>
            </div>
            <span class="badge bg-secondary">${order.status}</span>
          </li>
        `;
      }).join('');

      // Show ingredient prediction if locked
      if (activeMenu.status === 'locked') {
        try {
          const predData = await window.api.apiRequest(`/orders/predict`, {
            method: 'POST',
            body: JSON.stringify({ daily_menu_id: activeMenu.menu_id })
          });
          ingredientPredictionEl.innerHTML = `
            <div class="alert alert-info">
              <h6 class="mb-2">Recommended Ingredients (ML Prediction)</h6>
              <ul class="mb-0">
                ${Object.entries(predData.ingredients || {}).map(([name, qty]) =>
                  `<li>${name}: ${qty} units</li>`
                ).join('')}
              </ul>
            </div>
          `;
          predictIngredientsBtn.style.display = 'none';
        } catch (predError) {
          ingredientPredictionEl.innerHTML = '';
        }
      }

      lockOrdersBtn.disabled = activeMenu.status === 'locked';
      lockOrdersBtn.textContent = activeMenu.status === 'locked' ? 'Locked' : 'Lock Service';
      unlockOrdersBtn.style.display = activeMenu.status === 'locked' ? 'inline-block' : 'none';
      predictIngredientsBtn.style.display = activeMenu.status === 'locked' ? 'inline-block' : 'none';

    } catch (error) {
      serviceMetaEl.textContent = 'Error loading menu';
      orderListEl.innerHTML = `<li class="list-group-item text-danger">${window.ui.sanitizeUserError(error)}</li>`;
      ingredientPredictionEl.innerHTML = '';
      lastLoadedOrders = [];
    }
  }

  // Update quantity via buttons
  function setupQuantityControls() {
    const decreaseBtn = orderQuantityInput.previousElementSibling;
    const increaseBtn = orderQuantityInput.nextElementSibling;

    if (decreaseBtn && decreaseBtn.tagName === 'BUTTON') {
      decreaseBtn.addEventListener('click', () => {
        let value = parseInt(orderQuantityInput.value, 10);
        if (value > 1) {
          orderQuantityInput.value = value - 1;
        }
      });
    }

    if (increaseBtn && increaseBtn.tagName === 'BUTTON') {
      increaseBtn.addEventListener('click', () => {
        let value = parseInt(orderQuantityInput.value, 10);
        orderQuantityInput.value = value + 1;
      });
    }
  }

  // Create new order (or add to draft)
  function addToDraft() {
    const dishId = parseInt(dishSelect.value, 10);
    const quantity = parseInt(orderQuantityInput.value, 10);
    const customerName = customerNameInput.value.trim() || 'Walk-in';
    const notes = orderNotesInput.value.trim();

    if (!dishId || !quantity || quantity <= 0) {
      window.ui.showToast('Please select a dish and valid quantity', 'warning');
      return;
    }

    // Initialize or update draft order
    if (!draftOrder) {
      draftOrder = {
        customer_name: customerName,
        notes: notes,
        items: []
      };
    }

    // Check if dish already in draft
    const existingItem = draftOrder.items.find(item => item.dish_id === dishId);
    if (existingItem) {
      existingItem.quantity += quantity;
    } else {
      draftOrder.items.push({ dish_id: dishId, quantity, notes });
    }

    window.ui.showToast(`Added ${quantity}x dish ID:${dishId} to order`, 'success');

    // Reset form for next item
    orderQuantityInput.value = '1';
    orderNotesInput.value = '';

    // Update service overview immediately
    updateServiceOverview();
  }

  // Update service overview display without full reload
  function updateServiceOverview() {
    if (!orderListEl || !activeMenu) return;

    // Combine cached backend orders with draft items for immediate feedback
    const displayOrders = [...lastLoadedOrders];
    if (draftOrder && draftOrder.items.length) {
      // Add draft items as a pseudo-order for display
      displayOrders.unshift({
        id: 'draft',
        customer_name: draftOrder.customer_name || 'Walk-in',
        notes: draftOrder.notes,
        items: draftOrder.items.map(item => ({
          dish_id: item.dish_id,
          quantity: item.quantity,
          notes: item.notes || ''
        })),
        status: 'Draft',
        placed_at: new Date().toISOString()
      });
    }

    if (!displayOrders.length) {
      orderListEl.innerHTML = '<li class="list-group-item">No orders yet for this service</li>';
      return;
    }

    // Show orders (including draft pseudo-order)
    orderListEl.innerHTML = displayOrders.map(order => {
      // Handle draft pseudo-order differently
      if (order.id === 'draft') {
        return `
          <li class="list-group-item d-flex justify-content-between align-items-center border-0">
            <div>
              <div><strong>Customer:</strong> ${order.customer_name || 'Guest'}</div>
              <div class="text-muted">
                ${order.items?.map(item =>
                  `${item.quantity}x Dish ID:${item.dish_id}`
                ).join(', ') || 'N/A'}
              </div>
              <small class="text-muted">Status: Draft | Just now</small>
            </div>
            <span class="badge bg-info">Draft</span>
          </li>
        `;
      }

      // Regular order from backend
      return `
        <li class="list-group-item d-flex justify-content-between align-items-center">
          <div>
            <div><strong>Customer:</strong> ${order.customer_name || 'Guest'}</div>
            <div class="text-muted">
              ${order.items?.map(item =>
                `${item.quantity}x Dish ID:${item.dish_id}`
              ).join(', ') || 'N/A'}
              </div>
              <small class="text-muted">Status: ${order.status} | ${new Date(order.placed_at).toLocaleString()}</small>
            </div>
            <span class="badge bg-secondary">${order.status}</span>
          </li>
        `;
      }).join('');
  }

  // Create the actual order
  async function createOrder() {
    if (!draftOrder || !draftOrder.items.length) {
      window.ui.showToast('No items to create order', 'warning');
      return;
    }

    if (!activeMenu) {
      window.ui.showToast('No active menu', 'warning');
      return;
    }

    try {
      // Create order with all items in one atomic request
      const response = await window.api.apiRequest('/orders', {
        method: 'POST',
        body: JSON.stringify({
          daily_menu_id: activeMenu.menu_id,
          customer_name: draftOrder.customer_name,
          notes: draftOrder.notes,
          items: draftOrder.items.map(item => ({
            dish_id: item.dish_id,
            quantity: item.quantity,
            notes: item.notes
          }))
        })
      });

      window.ui.showToast('Order created successfully', 'success');
      draftOrder = null; // Reset draft

      // Reset form
      customerNameInput.value = 'Walk-in';
      orderNotesInput.value = '';
      orderQuantityInput.value = '1';
      dishSelect.value = '';

      await loadOrders();
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Failed to create order'), 'error');
    }
  }

  async function lockOrders() {
    if (!activeMenu) return;

    if (!confirm('Lock this service? No more orders can be placed.')) return;

    try {
      await window.api.apiRequest('/orders/lock', {
        method: 'POST',
        body: JSON.stringify({ daily_menu_id: activeMenu.menu_id })
      });
      window.ui.showToast('Service locked', 'success');
      await loadOrders();
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Failed to lock service'), 'error');
    }
  }

  // Unlock orders button
  async function unlockOrders() {
    if (!activeMenu) return;

    if (!confirm('Unlock this service? Orders can be placed again.')) return;

    try {
      await window.api.apiRequest('/orders/unlock', {
        method: 'POST',
        body: JSON.stringify({ daily_menu_id: activeMenu.menu_id })
      });
      window.ui.showToast('Service unlocked', 'success');
      await loadOrders();
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Failed to unlock service'), 'error');
    }
  }

  // Predict ingredients button
  if (predictIngredientsBtn) {
    predictIngredientsBtn.addEventListener('click', async () => {
      if (!activeMenu) return;
      try {
        const predData = await window.api.apiRequest(`/orders/predict`, {
          method: 'POST',
          body: JSON.stringify({ daily_menu_id: activeMenu.menu_id })
        });
        ingredientPredictionEl.innerHTML = `
          <div class="alert alert-info">
            <h6 class="mb-2">Recommended Ingredients (ML Prediction)</h6>
            <ul class="mb-0">
              ${Object.entries(predData.ingredients || {}).map(([name, qty]) =>
                `<li>${name}: ${qty} units</li>`
              ).join('')}
            </ul>
          </div>
        `;
      } catch (error) {
        window.ui.showToast(window.ui.sanitizeUserError(error), 'error');
      }
    });
  }

  // Add to order button (for accumulating items)
  if (addToOrderBtn) {
    addToOrderBtn.addEventListener('click', addToDraft);
  }

  // Create order form submit
  if (orderForm) {
    orderForm.addEventListener('submit', (e) => {
      e.preventDefault();
      createOrder();
    });
  }

  // Initial load
  await loadDishes();
  await loadOrders();
  setupQuantityControls();
  setInterval(loadOrders, 5000);
});