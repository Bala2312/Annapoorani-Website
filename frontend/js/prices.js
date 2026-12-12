document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#priceStatus');
  const setStatus = (message, variant = 'info') => {
    status.textContent = message;
    status.className = `alert alert-${variant}`;
  };
  let settings = {};
  try {
    const data = await window.api.apiRequest('/settings/operational');
    settings = data.saved || data;
  } catch (error) {
    // The settings endpoint can still expose defaults.
  }

  document.querySelector('#gstRate').value = settings.gst_rate ?? 18;
  document.querySelector('#deliveryFee').value = settings.delivery_fee ?? 0;
  document.querySelector('#packingFee').value = settings.extra_fees?.packing_fee ?? 0;
  document.querySelector('#serviceFee').value = settings.extra_fees?.service_fee ?? 0;

  document.querySelector('#saveCharges').addEventListener('click', async () => {
    const payload = {
      gst_rate: Number(document.querySelector('#gstRate').value),
      delivery_fee: Number(document.querySelector('#deliveryFee').value),
      extra_fees: {
        packing_fee: Number(document.querySelector('#packingFee').value),
        service_fee: Number(document.querySelector('#serviceFee').value),
      },
      public_ordering_enabled: false,
    };
    try {
      await window.api.apiRequest('/settings/operational', { method: 'PUT', body: JSON.stringify(payload) });
      setStatus('Charges saved.', 'success');
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to save charges.'), 'danger');
    }
  });

  try {
    const dishes = await window.api.apiRequest('/sop/dishes');
    const menu = await window.api.apiRequest('/menu/today');
    const menuByDish = Object.fromEntries((menu.menu || []).map((item) => [item.dish_id, item.unit_price]));
    document.querySelector('#dishPrices').innerHTML = (dishes.dishes || []).map((dish) => `
      <tr>
        <td>${window.ui.escapeHtml(dish.name)}</td>
        <td><input type="number" min="0.01" step="0.01" class="form-control form-control-sm" data-dish-price="${Number(dish.id)}" value="${menuByDish[dish.id] ?? ''}" /></td>
        <td><button type="button" class="btn btn-sm btn-primary" data-save-dish-price="${Number(dish.id)}">Save</button></td>
      </tr>
    `).join('');
    document.querySelectorAll('[data-save-dish-price]').forEach((button) => {
      button.addEventListener('click', async () => {
        const dishId = Number(button.dataset.saveDishPrice);
        const input = document.querySelector(`[data-dish-price="${dishId}"]`);
        const price = Number(input.value);
        if (!Number.isFinite(price) || price <= 0) {
          setStatus('Enter a valid dish price.', 'warning');
          return;
        }
        try {
          await window.api.apiRequest(`/menu/dish/${dishId}/price`, {
            method: 'PUT',
            body: JSON.stringify({ unit_price: price }),
          });
          setStatus('Dish price saved.', 'success');
        } catch (error) {
          setStatus(window.ui.sanitizeUserError(error, 'Unable to save dish price.'), 'danger');
        }
      });
    });
  } catch (error) {
    setStatus(window.ui.sanitizeUserError(error, 'Unable to load dish prices.'), 'danger');
  }
});
