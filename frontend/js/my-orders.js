document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#customerOrderStatus');
  const root = document.querySelector('#customerOrders');
  const setStatus = (message, variant) => {
    status.textContent = message;
    status.className = `alert alert-${variant}`;
  };
  let lastSnapshot = '';
  let lastStatuses = null;

  async function loadMyOrders() {
    const data = await window.api.apiRequest('/orders/mine');
    const orders = data.orders || [];
    const snapshot = JSON.stringify(orders);
    if (snapshot === lastSnapshot) return;
    lastSnapshot = snapshot;
    // Tell the customer when the kitchen moves one of their orders along.
    const statuses = new Map(orders.map((order) => [order.id, `${order.confirmation_status}/${order.status}/${order.payment_status}`]));
    if (lastStatuses) {
      orders.forEach((order) => {
        const previous = lastStatuses.get(order.id);
        if (previous && previous !== statuses.get(order.id)) {
          const [, oldStatus, oldPayment] = previous.split('/');
          const change = oldStatus !== order.status
            ? `is now ${window.ui.orderStatusText(order.status)}`
            : oldPayment !== order.payment_status ? `payment: ${order.payment_status}` : '';
          if (change) window.ui.showToast(`Order #${order.id} ${change}`, 'success');
        }
      });
    }
    lastStatuses = statuses;
    const esc = window.ui.escapeHtml;
    const money = (value) => (value == null ? '—' : `₹${Number(value).toFixed(2)}`);
    const live = (order) => !['delivered', 'fulfilled', 'cancelled'].includes(order.status);
    root.innerHTML = orders.length ? `<div class="ao-orders">${orders.map((order) => {
      const canCancel = order.can_cancel === true;
      const canRefund = order.can_refund === true;
      const tracker = window.orderTracker ? window.orderTracker.trackerHtml(order) : '';
      return `<article class="ao-order-row">
        ${live(order) ? tracker : ''}
        <header>
          <strong>Order #${Number(order.id)}</strong>
          <span class="ao-status-chip">${esc(window.ui.orderStatusText(order.status))}</span>
          <small class="text-muted">${order.placed_at ? new Date(order.placed_at).toLocaleString() : ''}</small>
        </header>
        <div class="ao-order-items">${order.items.map((item) => `${Number(item.quantity)} × ${esc(item.dish_name)}`).join(' · ')}</div>
        <div class="d-flex flex-wrap gap-3 small">
          <span>Total: <b>${money(order.total_amount)}</b></span>
          <span>Payment: ${esc(order.payment_status)}</span>
          ${order.refund_status && order.refund_status !== 'none' ? `<span>Refund: ${esc(order.refund_status)}${Number(order.refund_amount) ? ` (${money(order.refund_amount)})` : ''}</span>` : ''}
        </div>
        <div class="ao-order-actions">
          <a class="btn btn-sm btn-outline-primary" href="/api/orders/mine/${encodeURIComponent(order.id)}/invoice" target="_blank" rel="noopener">Receipt</a>
          ${canCancel ? `<button type="button" class="btn btn-sm btn-outline-danger" data-cancel-order="${order.id}">Cancel</button>` : ''}
          ${canRefund ? `<button type="button" class="btn btn-sm btn-outline-warning" data-refund-order="${order.id}">Apply for refund</button>` : ''}
        </div>
      </article>`;
    }).join('')}</div>` : '<p class="text-muted mb-0">No orders yet. <a href="/menu.html">Order your first meal</a>.</p>';
    root.querySelectorAll('[data-cancel-order]').forEach((button) => {
      button.addEventListener('click', async () => {
        const reason = window.prompt('Reason for cancellation (optional):');
        if (reason === null) return; // backed out: keep the order
        button.disabled = true;
        try {
          await window.api.apiRequest(`/orders/mine/${encodeURIComponent(button.dataset.cancelOrder)}/cancel`, {
            method: 'POST',
            body: JSON.stringify({ reason }),
          });
          setStatus('Order cancelled.', 'success');
          await loadMyOrders();
        } catch (error) {
          setStatus(window.ui.sanitizeUserError(error, 'Unable to cancel order.'), 'danger');
          button.disabled = false;
        }
      });
    });
    root.querySelectorAll('[data-refund-order]').forEach((button) => {
      button.addEventListener('click', async () => {
        const reason = window.prompt('Reason for refund (optional):');
        if (reason === null) return;
        button.disabled = true;
        try {
          await window.api.apiRequest(`/orders/mine/${encodeURIComponent(button.dataset.refundOrder)}/refund`, {
            method: 'POST',
            body: JSON.stringify({ reason }),
          });
          setStatus('Refund request submitted. The kitchen will review it.', 'success');
          await loadMyOrders();
        } catch (error) {
          setStatus(window.ui.sanitizeUserError(error, 'Unable to apply for refund.'), 'danger');
          button.disabled = false;
        }
      });
    });
  }

  try {
    await loadMyOrders();
    window.api.livePoll(loadMyOrders, 10000);
  } catch (error) {
    setStatus(window.ui.sanitizeUserError(error, 'Unable to load your orders.'), 'danger');
  }
});
