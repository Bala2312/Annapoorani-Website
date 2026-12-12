document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#customerOrderStatus');
  const root = document.querySelector('#customerOrders');
  const setStatus = (message, variant) => {
    status.textContent = message;
    status.className = `alert alert-${variant}`;
  };
  try {
    const data = await window.api.apiRequest('/orders/mine');
    const orders = data.orders || [];
    root.innerHTML = orders.length ? `
      <div class="table-responsive"><table class="table mb-0">
        <thead><tr><th>Order</th><th>Items</th><th>Status</th><th>Payment</th><th>Refund</th><th>Action</th></tr></thead>
        <tbody>${orders.map((order) => `
          <tr>
            <td>#${order.id}<br><small class="text-muted">${order.placed_at ? new Date(order.placed_at).toLocaleString() : ''}</small></td>
            <td>${order.items.map((item) => `${item.quantity} × ${window.ui.escapeHtml(item.dish_name)}`).join('<br>')}</td>
            <td>${window.ui.escapeHtml(order.confirmation_status)} / ${window.ui.escapeHtml(order.status)}</td>
            <td>${window.ui.escapeHtml(order.payment_status)}</td>
            <td>${window.ui.escapeHtml(order.refund_status)}</td>
            <td>${['placed','confirmed'].includes(order.status) && order.payment_status !== 'paid'
              ? `<button type="button" class="btn btn-sm btn-outline-danger" data-cancel-order="${order.id}">Cancel</button>`
              : 'No action available'}</td>
          </tr>
        `).join('')}</tbody>
      </table></div>
    ` : '<p class="text-muted mb-0">No orders have been placed.</p>';
    root.querySelectorAll('[data-cancel-order]').forEach((button) => {
      button.addEventListener('click', async () => {
        const reason = window.prompt('Reason for cancellation (optional):') || '';
        button.disabled = true;
        try {
          await window.api.apiRequest(`/orders/mine/${encodeURIComponent(button.dataset.cancelOrder)}/cancel`, {
            method: 'POST',
            body: JSON.stringify({ reason }),
          });
          setStatus('Order cancelled.', 'success');
          window.location.reload();
        } catch (error) {
          setStatus(window.ui.sanitizeUserError(error, 'Unable to cancel order.'), 'danger');
          button.disabled = false;
        }
      });
    });
  } catch (error) {
    setStatus(window.ui.sanitizeUserError(error, 'Unable to load your orders.'), 'danger');
  }
});
