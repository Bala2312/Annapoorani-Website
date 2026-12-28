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
  const predictIngredientsBtn = document.querySelector('#predictIngredients');
  const reopenServiceBtn = document.querySelector('#reopenService');
  const menuDishListEl = document.querySelector('#menuDishList');
  const menuStatusEl = document.querySelector('#menuStatus');
  const openServiceBtn = document.querySelector('#openService');
  const addToOrderBtn = document.querySelector('#addToOrder');
  const orderForm = document.querySelector('#orderForm');

  let activeMenu = null;
  let allDishes = [];
  let selectedMenuDishIds = new Set();
  let menuPriceValues = new Map();
  let loadedMenuId = null;
  let draftOrder = null; // Stores items before creating order
  let lastLoadedOrders = []; // Cache of last loaded backend orders
  const nextOrderStatuses = {
    placed: ['preparing', 'cancelled'],
    included_in_batch: ['preparing', 'cancelled'],
    confirmed: ['preparing', 'cancelled'],
    preparing: ['ready', 'cancelled'],
    ready: ['delivered'],
    out_for_delivery: ['delivered'],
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

  function renderMenuDishOptions(locked = false) {
    menuDishListEl.innerHTML = allDishes.length ? allDishes.map((dish) => `
      <div class="col-md-6">
        <div class="border rounded p-3 h-100">
          <label class="form-check w-100">
            <input class="form-check-input menu-dish-option me-2" type="checkbox" value="${Number(dish.id)}" ${selectedMenuDishIds.has(Number(dish.id)) ? 'checked' : ''} ${locked || !dish.has_sop ? 'disabled' : ''}>
            <span class="form-check-label">${escapeHtml(dish.name)} <small class="text-muted">${escapeHtml(dish.code)}${dish.is_combo ? ' · Combo' : ''}${dish.has_sop ? '' : ' · Add SOP first'}</small></span>
          </label>
          <label class="form-label small mt-2 mb-1" for="menuPrice${Number(dish.id)}">Price per item (₹, before GST)</label>
          <input id="menuPrice${Number(dish.id)}" class="form-control form-control-sm menu-price-input" type="number" min="0.01" step="0.01" data-dish-id="${Number(dish.id)}" value="${escapeHtml(menuPriceValues.get(Number(dish.id)) || '')}" ${locked ? 'disabled' : ''}>
        </div>
      </div>
    `).join('') : '<p class="text-muted mb-0">Create dishes and SOPs before opening a service.</p>';
    openServiceBtn.disabled = locked || !Array.from(selectedMenuDishIds)
      .some((id) => allDishes.some((dish) => Number(dish.id) === id && dish.has_sop));
  }

  async function loadDishes() {
    try {
      const dishesData = await window.api.apiRequest('/sop/dishes');
      allDishes = dishesData.dishes || [];
      renderMenuDishOptions(activeMenu?.status === 'locked');
      populateOrderDishSelect();
    } catch (error) {
      dishSelect.innerHTML = '<option value="">Failed to load dishes</option>';
      menuStatusEl.textContent = window.ui.sanitizeUserError(error, 'Unable to load dishes.');
    }
  }

  function populateOrderDishSelect() {
    const activeDishIds = new Set((activeMenu?.menu || []).map((item) => Number(item.dish_id)));
    const availableDishes = allDishes.filter((dish) => activeDishIds.has(Number(dish.id)));
    dishSelect.innerHTML = availableDishes.map((dish) => {
      const menuItem = activeMenu.menu.find((item) => Number(item.dish_id) === Number(dish.id));
      const price = menuItem && menuItem.unit_price != null ? ` · ₹${Number(menuItem.unit_price).toFixed(2)}` : ' · Price not set';
      return `<option value="${Number(dish.id)}">${escapeHtml(dish.name)} (${escapeHtml(dish.code)}${price})</option>`;
    }).join('');
    if (!availableDishes.length) {
      dishSelect.innerHTML = '<option value="">Open a menu first</option>';
    }
  }
  function renderIngredientPrediction(data) {
    const predictions = data.predictions || [];
    if (!predictions.length) {
      ingredientPredictionEl.innerHTML = `<div class="alert alert-warning">${escapeHtml(data.message || 'No SOP-based ingredient requirements are available.')}</div>`;
      return;
    }

    const basis = data.status === 'ok'
      ? 'SOPs × locked orders, corrected by chef-log history'
      : 'SOPs × locked orders (no chef-log history yet, so no correction)';
    ingredientPredictionEl.innerHTML = `
      <div class="alert alert-info">
        <h6 class="mb-2">Ingredient pull list · ${escapeHtml(basis)}</h6>
        <div class="table-responsive">
          <table class="table table-sm mb-1">
            <thead><tr><th>Ingredient</th><th>SOP need</th><th>Predicted</th><th>In stock</th><th>Use</th><th>Shortage</th></tr></thead>
            <tbody>${predictions.map((item) => `
              <tr>
                <td>${escapeHtml(item.ingredient_name)} <small>${escapeHtml(item.unit)}</small></td>
                <td>${Number(item.baseline_quantity).toFixed(2)}</td>
                <td>${Number(item.predicted_quantity).toFixed(2)}</td>
                <td>${Number(item.available_quantity).toFixed(2)}</td>
                <td>${Number(item.recommended_use_quantity).toFixed(2)}</td>
                <td>${Number(item.shortage_quantity).toFixed(2)}</td>
              </tr>
            `).join('')}</tbody>
          </table>
        </div>
        <small>${escapeHtml(data.message || 'Quantities use the saved SOP and locked orders. The ML model is only used when trained data is available.')}</small>
      </div>
    `;
  }

  async function loadOrders() {
    try {
      const currentSelections = Array.from(menuDishListEl.querySelectorAll('.menu-dish-option:checked'))
        .map((input) => Number(input.value));
      if (menuDishListEl.querySelectorAll('.menu-dish-option').length) {
        selectedMenuDishIds = new Set(currentSelections);
      }

      // Bypass the short public cache: the kitchen must see its own change at once.
      const menuData = await window.api.apiRequest(`/menu/today?fresh=${Date.now()}`);
      const menus = menuData.menu || [];
      const nextMenu = menus.length ? {
        ...menus[0],
        menu: menus.map((item) => ({
          dish_id: item.dish_id,
          dish_name: item.dish_name,
          unit_price: item.unit_price,
          status: item.status,
        })),
      } : null;

      if ((nextMenu?.menu_id ?? null) !== loadedMenuId) {
        selectedMenuDishIds = new Set((nextMenu?.menu || []).map((item) => Number(item.dish_id)));
        menuPriceValues = new Map((nextMenu?.menu || []).map((item) => [
          Number(item.dish_id),
          item.unit_price == null ? '' : String(item.unit_price),
        ]));
        loadedMenuId = nextMenu?.menu_id ?? null;
      }
      activeMenu = nextMenu;
      renderMenuDishOptions(activeMenu?.status === 'locked');
      populateOrderDishSelect();

      if (!activeMenu) {
        menuStatusEl.textContent = 'Service closed · choose dishes with saved SOPs, then open the service.';
        serviceMetaEl.textContent = 'No service is open for today.';
        orderListEl.innerHTML = '<li class="list-group-item">No orders</li>';
        ingredientPredictionEl.innerHTML = '';
        lastLoadedOrders = [];
        openServiceBtn.disabled = !menuDishListEl.querySelector('.menu-dish-option:checked');
        lockOrdersBtn.disabled = true;
        predictIngredientsBtn.style.display = 'none';
        if (reopenServiceBtn) reopenServiceBtn.style.display = 'none';
        orderForm.querySelectorAll('input, select, textarea, button').forEach((control) => { control.disabled = true; });
        return;
      }

      menuStatusEl.textContent = activeMenu.status === 'locked'
        ? 'Service locked · customers can no longer place orders.'
        : 'Service open · customers can place orders until you lock it.';
      serviceMetaEl.textContent = `Service: ${activeMenu.meal_service} | Date: ${activeMenu.service_date}`;
      openServiceBtn.disabled = activeMenu.status === 'locked';
      orderForm.querySelectorAll('input, select, textarea, button').forEach((control) => {
        control.disabled = activeMenu.status !== 'published';
      });
      lockOrdersBtn.disabled = activeMenu.status === 'locked';
      lockOrdersBtn.textContent = activeMenu.status === 'locked' ? 'Locked' : 'Lock Service';
      predictIngredientsBtn.style.display = activeMenu.status === 'locked' ? 'inline-block' : 'none';
      if (reopenServiceBtn) reopenServiceBtn.style.display = activeMenu.status === 'locked' ? 'inline-block' : 'none';

      const ordersData = await window.api.apiRequest(`/orders/service/${activeMenu.menu_id}`);
      const orders = ordersData.orders || [];
      lastLoadedOrders = orders;
      const displayOrders = [...orders];
      if (draftOrder && draftOrder.items.length) {
        displayOrders.unshift({
          id: 'draft',
          customer_name: draftOrder.customer_name || 'Walk-in',
          notes: draftOrder.notes,
          items: draftOrder.items.map((item) => {
            const dish = activeMenu.menu.find((entry) => Number(entry.dish_id) === Number(item.dish_id));
            return { ...item, dish_name: dish?.dish_name, unit_price: dish?.unit_price ?? null };
          }),
          status: 'Draft',
          placed_at: new Date().toISOString(),
        });
      }

      // Website orders carry a fixed system sentence; show only what the customer wrote.
      const customerNote = (notes) => String(notes || '')
        .split('|')
        .map((part) => part.trim())
        .filter((part) => part && !part.startsWith('Order request submitted'))
        .map((part) => part.replace(/^Customer note:\s*/, ''))
        .join(' · ');
      const money = (value) => (value == null ? '—' : `₹${Number(value).toFixed(2)}`);
      const when = (value) => (value ? new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '');
      // WhatsApp orders pay by UPI link; the kitchen confirms once the money arrives.
      const awaitingUpi = (order) => order.source === 'whatsapp' && order.payment_status !== 'paid'
        && !['cancelled', 'payment_pending'].includes(order.status) && order.id !== 'draft';
      orderListEl.innerHTML = displayOrders.length ? displayOrders.map((order) => `
        <li class="list-group-item order-detail-card ${order.source === 'whatsapp' ? 'order-from-whatsapp' : ''}" data-order-card="${escapeHtml(String(order.id))}">
          <div class="order-detail-head">
            <div>
              <div class="order-detail-id">${order.id === 'draft' ? 'Draft order' : `Order #${Number(order.id)}`}</div>
              <div class="small text-muted">${escapeHtml(when(order.placed_at))}</div>
            </div>
            <div class="order-detail-badges">
              ${order.source === 'whatsapp' ? '<span class="badge order-badge-whatsapp">WhatsApp order</span>' : ''}
              <span class="badge bg-secondary">${escapeHtml(String(order.status).replaceAll('_', ' '))}</span>
              ${order.payment_status ? `<span class="badge ${order.payment_status === 'paid' ? 'bg-success' : 'bg-warning text-dark'}">${escapeHtml(order.payment_status)}</span>` : ''}
              ${order.payment_provider ? `<span class="badge bg-light text-dark border">${escapeHtml(({ cash: 'Cash on delivery', upi: 'UPI on delivery', razorpay: 'Online (Razorpay)', manual: 'Pay on delivery', upi_link: 'UPI link' })[order.payment_provider] || order.payment_provider)}</span>` : ''}
            </div>
          </div>
          <div class="order-detail-grid">
            <div><span class="order-detail-label">Customer</span>${escapeHtml(order.customer_name || 'Guest')}</div>
            <div><span class="order-detail-label">Phone</span>${order.customer_phone ? `<a href="tel:${escapeHtml(order.customer_phone)}">${escapeHtml(order.customer_phone)}</a>` : '—'}${order.source === 'whatsapp' && order.customer_phone ? ` · <a href="https://wa.me/${escapeHtml(String(order.customer_phone).replace(/\D/g, ''))}" target="_blank" rel="noopener">WhatsApp</a>` : ''}</div>
            <div><span class="order-detail-label">Email</span>${order.customer_email ? escapeHtml(order.customer_email) : '—'}</div>
            <div><span class="order-detail-label">Confirmation</span>${escapeHtml(order.confirmation_status || '—')}</div>
            <div class="order-detail-wide"><span class="order-detail-label">Delivery address</span>${order.delivery_address ? escapeHtml(order.delivery_address) : 'Pickup / not provided'}</div>
            ${order.allergy_notes ? `<div class="order-detail-wide order-detail-allergy"><span class="order-detail-label">⚠ Customer allergy</span>${escapeHtml(order.allergy_notes)}</div>` : ''}
            ${customerNote(order.notes) ? `<div class="order-detail-wide"><span class="order-detail-label">Customer note</span>${escapeHtml(customerNote(order.notes))}</div>` : ''}
          </div>
          <div class="order-detail-table-wrap">
          <table class="table table-sm order-detail-items mb-2">
            <thead><tr><th>Item</th><th class="text-end">Qty</th><th class="text-end">Price</th><th class="text-end">Amount</th></tr></thead>
            <tbody>${(order.items || []).map((item) => `
              <tr>
                <td>${escapeHtml(item.dish_name || `Dish ${item.dish_id}`)}${item.notes ? `<div class="small text-muted">${escapeHtml(item.notes)}</div>` : ''}</td>
                <td class="text-end">${Number(item.quantity)}</td>
                <td class="text-end">${money(item.unit_price)}</td>
                <td class="text-end">${money(item.line_total ?? (item.unit_price == null ? null : item.unit_price * item.quantity))}</td>
              </tr>`).join('') || '<tr><td colspan="4">No items</td></tr>'}</tbody>
            ${order.total_amount == null ? '' : `<tfoot>
              <tr><td colspan="3" class="text-end">Subtotal</td><td class="text-end">${money(order.subtotal)}</td></tr>
              <tr><td colspan="3" class="text-end">GST (${Number(order.gst_rate_percent ?? 18)}%)</td><td class="text-end">${money(order.gst)}</td></tr>
              ${Number(order.delivery_fee) ? `<tr><td colspan="3" class="text-end">Delivery</td><td class="text-end">${money(order.delivery_fee)}</td></tr>` : ''}
              ${Number(order.other_fees) ? `<tr><td colspan="3" class="text-end">Other fees</td><td class="text-end">${money(order.other_fees)}</td></tr>` : ''}
              <tr class="order-detail-total"><td colspan="3" class="text-end">Total</td><td class="text-end">${money(order.total_amount)}</td></tr>
            </tfoot>`}
          </table>
          </div>
          ${awaitingUpi(order) ? `
            <div class="order-upi-wait">
              <div><strong>Waiting for UPI payment of ${money(order.total_amount)}</strong>
                <div class="small">${order.payment_reference ? `Customer sent: ${escapeHtml(order.payment_reference)}` : 'Check your UPI app for this amount, then confirm.'}</div></div>
              <button type="button" class="btn btn-sm btn-success" data-payment-received="${Number(order.id)}">Payment received · confirm order</button>
            </div>` : ''}
          <div class="order-detail-actions">
            ${['placed', 'included_in_batch'].includes(order.status) && order.id !== 'draft' && !awaitingUpi(order)
              ? `<button type="button" class="btn btn-sm btn-success mt-2" data-confirm-order="${Number(order.id)}">Accept order</button>`
              : ''}
            ${order.id !== 'draft' && ['confirmed', 'preparing', 'ready', 'out_for_delivery', 'delivered', 'fulfilled'].includes(order.status) ? `
              <label class="order-packed ${['out_for_delivery', 'delivered', 'fulfilled'].includes(order.status) ? 'is-packed' : ''}">
                <input type="checkbox" data-packed-order="${Number(order.id)}" ${['out_for_delivery', 'delivered', 'fulfilled'].includes(order.status) ? 'checked disabled' : ''} />
                <span class="order-packed-box" aria-hidden="true"></span>
                <span>${['out_for_delivery', 'delivered', 'fulfilled'].includes(order.status) ? 'Item packed · out for delivery' : 'Item packed (sends it out for delivery)'}</span>
              </label>` : ''}
            ${order.id !== 'draft' ? `<a class="btn btn-sm btn-outline-primary mt-2 ms-1" href="/api/orders/${Number(order.id)}/invoice" target="_blank" rel="noopener">Receipt</a>` : ''}
            ${(nextOrderStatuses[order.status] || []).map((nextStatus) => `
              <button type="button" class="btn btn-sm btn-outline-success mt-2 ms-1" data-order-lifecycle="${Number(order.id)}" data-next-status="${escapeHtml(nextStatus)}">Mark ${escapeHtml(nextStatus.replaceAll('_', ' '))}</button>
            `).join('')}
            ${order.id !== 'draft' ? `
              <div class="d-flex gap-2 mt-2 flex-wrap">
                <select class="form-select form-select-sm" style="max-width:145px" data-payment-status="${Number(order.id)}">
                  ${['unpaid','paid','failed','refunded'].map((value) => `<option value="${value}" ${order.payment_status === value ? 'selected' : ''}>${value}</option>`).join('')}
                </select>
                <input class="form-control form-control-sm" style="max-width:180px" data-payment-reference="${Number(order.id)}" value="${escapeHtml(order.payment_reference || '')}" placeholder="Payment reference" />
                <button type="button" class="btn btn-sm btn-outline-secondary" data-save-payment="${Number(order.id)}">Save payment</button>
              </div>` : ''}
            ${order.refund_status === 'requested'
              ? `<button type="button" class="btn btn-sm btn-warning mt-2 ms-1" data-approve-refund="${Number(order.id)}">Mark refunded</button><button type="button" class="btn btn-sm btn-outline-secondary mt-2 ms-1" data-reject-refund="${Number(order.id)}">Reject refund</button>`
              : ''}
          </div>
        </li>
      `).join('') : '<li class="list-group-item">No orders yet for this service</li>';

      orderListEl.querySelectorAll('[data-payment-received]').forEach((button) => {
        button.addEventListener('click', async () => {
          button.disabled = true;
          try {
            await window.api.apiRequest(`/orders/${encodeURIComponent(button.dataset.paymentReceived)}/payment-received`, {
              method: 'POST',
              body: JSON.stringify({}),
            });
            window.ui.showToast(`Payment received. Order #${button.dataset.paymentReceived} is confirmed and the customer is told on WhatsApp.`, 'success');
            await loadOrders();
          } catch (error) {
            window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to confirm the payment.'), 'error');
            button.disabled = false;
          }
        });
      });
      orderListEl.querySelectorAll('[data-confirm-order]').forEach((button) => {
        button.addEventListener('click', async () => {
          button.disabled = true;
          try {
            await window.api.apiRequest(`/orders/${encodeURIComponent(button.dataset.confirmOrder)}/confirm`, { method: 'POST' });
            window.ui.showToast('Order accepted. The customer now sees it cooking.', 'success');
            await loadOrders();
          } catch (error) {
            window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to confirm order.'), 'error');
            button.disabled = false;
          }
        });
      });
      orderListEl.querySelectorAll('[data-packed-order]').forEach((box) => {
        box.addEventListener('change', async () => {
          if (!box.checked) return;
          box.disabled = true;
          try {
            await window.api.apiRequest(`/orders/${encodeURIComponent(box.dataset.packedOrder)}/status`, {
              method: 'POST',
              body: JSON.stringify({ status: 'out_for_delivery' }),
            });
            window.ui.showToast(`Order #${box.dataset.packedOrder} packed and out for delivery.`, 'success');
            await loadOrders();
          } catch (error) {
            box.checked = false;
            box.disabled = false;
            window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to mark the order packed.'), 'error');
          }
        });
      });
      orderListEl.querySelectorAll('[data-order-lifecycle]').forEach((button) => {
        button.addEventListener('click', async () => {
          button.disabled = true;
          try {
            const result = await window.api.apiRequest(`/orders/${encodeURIComponent(button.dataset.orderLifecycle)}/status`, {
              method: 'POST',
              body: JSON.stringify({ status: button.dataset.nextStatus }),
            });
            const delivery = Object.entries(result.notification_delivery || {}).map(([channel, state]) => `${channel}: ${state}`).join(', ');
            if (delivery) window.ui.showToast(`Order updated; notifications — ${delivery}`, 'success');
            await loadOrders();
          } catch (error) {
            window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to update order status.'), 'error');
            button.disabled = false;
          }
        });
      });
      orderListEl.querySelectorAll('[data-save-payment]').forEach((button) => {
        button.addEventListener('click', async () => {
          button.disabled = true;
          const orderId = button.dataset.savePayment;
          try {
            const result = await window.api.apiRequest(`/orders/${encodeURIComponent(orderId)}/payment`, {
              method: 'POST',
              body: JSON.stringify({
                payment_status: orderListEl.querySelector(`[data-payment-status="${orderId}"]`).value,
                payment_provider: (lastLoadedOrders.find((o) => String(o.id) === String(orderId)) || {}).payment_provider || 'manual',
                payment_reference: orderListEl.querySelector(`[data-payment-reference="${orderId}"]`).value.trim(),
              }),
            });
            const delivery = Object.entries(result.notification_delivery || {}).map(([channel, state]) => `${channel}: ${state}`).join(', ');
            window.ui.showToast(delivery ? `Payment saved; notifications — ${delivery}` : 'Payment status saved.', 'success');
            await loadOrders();
          } catch (error) {
            window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to save payment status.'), 'error');
            button.disabled = false;
          }
        });
      });
      orderListEl.querySelectorAll('[data-approve-refund]').forEach((button) => {
        button.addEventListener('click', () => processRefund(button, 'processed'));
      });
      orderListEl.querySelectorAll('[data-reject-refund]').forEach((button) => {
        button.addEventListener('click', () => processRefund(button, 'rejected'));
      });

      if (activeMenu.status === 'locked') {
        try {
          const predData = await window.api.apiRequest('/orders/predict', {
            method: 'POST',
            body: JSON.stringify({ daily_menu_id: activeMenu.menu_id }),
          });
          renderIngredientPrediction(predData);
        } catch (predError) {
          ingredientPredictionEl.innerHTML = `<div class="alert alert-warning">${escapeHtml(window.ui.sanitizeUserError(predError, 'Ingredient recommendations are unavailable.'))}</div>`;
        }
      } else {
        ingredientPredictionEl.innerHTML = '';
      }
    } catch (error) {
      serviceMetaEl.textContent = 'Error loading service';
      orderListEl.innerHTML = `<li class="list-group-item text-danger">${escapeHtml(window.ui.sanitizeUserError(error))}</li>`;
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

    window.ui.showToast(`Added ${quantity} × ${activeMenu?.menu.find((entry) => Number(entry.dish_id) === dishId)?.dish_name || 'dish'} to the order`, 'success');

    // Reset form for next item
    orderQuantityInput.value = '1';
    orderNotesInput.value = '';

    // Update service overview immediately
    loadOrders();
  }

  async function processRefund(button, refundStatus) {
    const orderId = Number(button.dataset.approveRefund || button.dataset.rejectRefund);
    if (!orderId) return;
    const order = lastLoadedOrders.find((item) => Number(item.id) === orderId);
    button.disabled = true;
    try {
      await window.api.apiRequest(`/orders/${orderId}/refund`, {
        method: 'POST',
        body: JSON.stringify({
          refund_status: refundStatus,
          refund_amount: Number(order?.refund_amount || order?.total_amount || 0),
          // An accepted refund keeps the customer's own reason.
          refund_reason: refundStatus === 'rejected' ? 'Refund rejected by the kitchen' : '',
        }),
      });
      window.ui.showToast(refundStatus === 'rejected' ? 'Refund rejected.' : 'Marked as refunded.', 'success');
      await loadOrders();
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to update refund.'), 'error');
      button.disabled = false;
    }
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

  async function openService() {
    const dishIds = Array.from(menuDishListEl.querySelectorAll('.menu-dish-option:checked'))
      .map((input) => Number(input.value));
    if (!dishIds.length) {
      window.ui.showToast('Select at least one dish to open the service.', 'warning');
      return;
    }
    const menuItems = dishIds.map((dishId) => {
      const priceInput = menuDishListEl.querySelector(`.menu-price-input[data-dish-id="${dishId}"]`);
      return { dish_id: dishId, unit_price: Number(priceInput?.value) };
    });
    if (menuItems.some((item) => !Number.isFinite(item.unit_price) || item.unit_price <= 0)) {
      window.ui.showToast('Enter a price greater than ₹0 for every selected dish.', 'warning');
      return;
    }
    openServiceBtn.disabled = true;
    try {
      const opened = await window.api.apiRequest('/menu/open', {
        method: 'POST',
        body: JSON.stringify({ menu_items: menuItems, meal_service: 'lunch' })
      });
      const online = opened && opened.online_ordering;
      if (online && online.enabled === false) {
        window.ui.showToast(`Service opened, but customers cannot order online yet: ${online.reason || 'check Settings.'}`, 'warning');
      } else {
        window.ui.showToast('Service is open. Customers can now order these dishes at the prices you set.', 'success');
      }
      loadedMenuId = null;
      await loadOrders();
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to open the service.'), 'error');
      openServiceBtn.disabled = false;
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
        renderIngredientPrediction(predData);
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

  openServiceBtn.addEventListener('click', openService);
  if (reopenServiceBtn) {
    reopenServiceBtn.addEventListener('click', async () => {
      if (!activeMenu || activeMenu.status !== 'locked') return;
      if (!confirm('Reopen this service? Customers will be able to order again.')) return;
      try {
        await window.api.apiRequest('/orders/unlock', {
          method: 'POST',
          body: JSON.stringify({ daily_menu_id: activeMenu.menu_id })
        });
        window.ui.showToast('Service reopened. You can change dishes and prices, then press Open service.', 'success');
        ingredientPredictionEl.innerHTML = '';
        loadedMenuId = null;
        await loadOrders();
      } catch (error) {
        window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to reopen the service.'), 'error');
      }
    });
  }
  lockOrdersBtn.addEventListener('click', lockOrders);
  menuDishListEl.addEventListener('change', (event) => {
    if (!event.target.classList.contains('menu-dish-option')) return;
    const dishId = Number(event.target.value);
    if (event.target.checked) {
      selectedMenuDishIds.add(dishId);
    } else {
      selectedMenuDishIds.delete(dishId);
    }
    openServiceBtn.disabled = activeMenu?.status === 'locked' || !menuDishListEl.querySelector('.menu-dish-option:checked');
  });
  menuDishListEl.addEventListener('input', (event) => {
    if (!event.target.classList.contains('menu-price-input')) return;
    menuPriceValues.set(Number(event.target.dataset.dishId), event.target.value);
  });

  // Initial load
  await loadDishes();
  await loadOrders();
  setupQuantityControls();
  // Live kitchen queue: announce new orders as they arrive.
  let knownOrderIds = new Set((lastLoadedOrders || []).map((order) => order.id));
  window.api.livePoll(async () => {
    // Skip a refresh while the admin is typing or choosing (a redraw would wipe it).
    const focused = document.activeElement;
    if (focused && focused !== document.body && focused.matches('input, select, textarea')) return;
    await loadOrders();
    const fresh = (lastLoadedOrders || []).filter((order) => !knownOrderIds.has(order.id));
    fresh.forEach((order) => window.ui.showToast(`New order #${order.id}${order.customer_name ? ` from ${order.customer_name}` : ''}`, 'success'));
    knownOrderIds = new Set((lastLoadedOrders || []).map((order) => order.id));
  }, 5000);
});