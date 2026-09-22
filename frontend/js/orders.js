document.addEventListener('DOMContentLoaded', async () => {
  const dishSelect = document.querySelector('#dishSelect');
  const orderForm = document.querySelector('#orderForm');
  const lockButton = document.querySelector('#lockOrders');
  const listRoot = document.querySelector('#orderList');
  const serviceMeta = document.querySelector('#serviceMeta');
  const orderStatus = document.querySelector('#orderStatus');

  let activeMenu = null;
  let availableDishes = [];

  function setStatus(message, variant = 'info') {
    if (!orderStatus) return;
    orderStatus.textContent = message;
    orderStatus.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
    if (!message) {
      orderStatus.classList.add('d-none');
    }
  }

  function setListLoading() {
    if (!listRoot) return;
    listRoot.innerHTML = '<li class="list-group-item"><div class="loading-state">Loading orders…</div></li>';
  }

  async function loadDishes() {
    const data = await window.api.apiRequest('/sop/dishes');
    availableDishes = data.dishes || [];
    if (dishSelect) {
      dishSelect.innerHTML = availableDishes.map((dish) => `<option value="${dish.id}">${dish.name}</option>`).join('');
    }
  }

  async function loadMenu() {
    setListLoading();
    try {
      const data = await window.api.apiRequest('/menu/today');
      const menuData = data.menu || [];
      activeMenu = menuData[0] || null;

      if (!activeMenu) {
        if (serviceMeta) serviceMeta.textContent = 'No active menu found for today.';
        setStatus('No active service is available. Create a daily menu before placing orders.', 'warning');
        if (listRoot) {
          listRoot.innerHTML = '<li class="list-group-item"><div class="empty-state small">No service orders have been recorded yet.</div></li>';
        }
        if (lockButton) lockButton.disabled = true;
        return;
      }

      if (serviceMeta) {
        serviceMeta.textContent = `${activeMenu.meal_service || 'Lunch'} • ${activeMenu.service_date}`;
      }

      if (lockButton) {
        lockButton.disabled = false;
      }

      const orders = await window.api.apiRequest(`/orders/service/${activeMenu.menu_id}`);
      listRoot.innerHTML = (orders.orders || []).map((order) => `
        <li class="list-group-item">
          <div class="d-flex justify-content-between align-items-center gap-2">
            <strong>${order.customer_name || 'Customer'}</strong>
            <span class="status-badge ${order.status === 'included_in_batch' ? 'status-success' : 'status-secondary'}">${order.status}</span>
          </div>
          <small>${(order.items || []).map((item) => `${availableDishes.find((dish) => dish.id === item.dish_id)?.name || 'Dish'} x${item.quantity}`).join(', ') || 'No items listed'}</small>
        </li>
      `).join('') || '<li class="list-group-item"><div class="empty-state small">No orders placed yet for this service.</div></li>';
      setStatus('', 'info');
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to load this service. Please try again.');
      if (serviceMeta) serviceMeta.textContent = 'Service unavailable';
      setStatus(message, 'danger');
      if (listRoot) {
        listRoot.innerHTML = `<li class="list-group-item"><div class="empty-state small text-warning">${message}</div></li>`;
      }
    }
  }

  if (orderForm) {
    orderForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!activeMenu) {
        setStatus('Create a daily menu before placing orders.', 'warning');
        return;
      }

      const quantity = Number(document.querySelector('#orderQuantity').value);
      if (!quantity || quantity <= 0) {
        setStatus('Please enter a valid order quantity.', 'warning');
        return;
      }

      const submitButton = orderForm.querySelector('button[type="submit"]');
      const originalText = submitButton.textContent;
      submitButton.disabled = true;
      submitButton.classList.add('btn-spinner');
      submitButton.textContent = '';

      const payload = {
        daily_menu_id: activeMenu.menu_id,
        user_id: 1,
        dish_id: Number(dishSelect.value),
        quantity,
        customer_name: document.querySelector('#customerName').value.trim() || 'Web order',
        notes: document.querySelector('#orderNotes').value.trim(),
      };

      try {
        const response = await window.api.apiRequest('/orders', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        setStatus(`Order created (${response.status}).`, 'success');
        window.ui.showToast('Order saved', 'success');
        orderForm.reset();
        await loadMenu();
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to save order. Please try again.');
        setStatus(message, 'danger');
        window.ui.showToast(message, 'error');
      } finally {
        submitButton.disabled = false;
        submitButton.classList.remove('btn-spinner');
        submitButton.textContent = originalText;
      }
    });
  }

  if (lockButton) {
    lockButton.addEventListener('click', async () => {
      if (!activeMenu) {
        setStatus('No active service is available to lock.', 'warning');
        return;
      }
      lockButton.disabled = true;
      lockButton.classList.add('btn-spinner');
      try {
        await window.api.apiRequest('/orders/lock', {
          method: 'POST',
          body: JSON.stringify({ daily_menu_id: activeMenu.menu_id }),
        });
        setStatus(`Orders locked for ${activeMenu.meal_service || 'service'}.`, 'success');
        window.ui.showToast('Service locked', 'success');
        await loadMenu();
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to lock service. Please try again.');
        setStatus(message, 'danger');
        window.ui.showToast(message, 'error');
      } finally {
        lockButton.disabled = false;
        lockButton.classList.remove('btn-spinner');
      }
    });
  }

  await loadDishes();
  await loadMenu();
});
