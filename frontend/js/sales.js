document.addEventListener('DOMContentLoaded', async () => {
  const status = document.querySelector('#salesStatus');
  const dateFilter = document.querySelector('#salesDateFilter');
  let ledger = null;

  function formatMoney(value) {
    return `₹${Number(value || 0).toFixed(2)}`;
  }

  function salesStatus(order) {
    if (order.status === 'cancelled') return 'CANCELLED';
    if (order.refund_status === 'processed') return 'REFUNDED';
    if (['requested', 'approved'].includes(order.refund_status)) return 'REFUND';
    if (order.payment_status === 'paid') return 'PAID';
    return 'UNPAID';
  }

  function setStatus(message, variant = 'danger') {
    status.textContent = message;
    status.className = `alert alert-${variant}`;
  }

  function filteredOrders() {
    if (!ledger) return [];
    const selectedDate = dateFilter.value;
    return selectedDate ? ledger.orders.filter((order) => order.date === selectedDate) : ledger.orders;
  }

  function render() {
    const orders = filteredOrders();
    const dailyRows = dateFilter.value
      ? ledger.daily_totals.filter((row) => row.date === dateFilter.value)
      : ledger.daily_totals;
    // The cards add up the same day rows as the table (cancelled orders are not sales).
    const total = (key) => dailyRows.reduce((sum, row) => sum + Number(row[key] || 0), 0);
    document.querySelector('#salesOrderCount').textContent = String(orders.length);
    document.querySelector('#salesGross').textContent = formatMoney(total('gross_sales'));
    document.querySelector('#salesRefunds').textContent = formatMoney(total('refunds'));
    document.querySelector('#salesNet').textContent = formatMoney(total('net_sales'));
    document.querySelector('#salesDailyRows').innerHTML = dailyRows.length
      ? dailyRows.map((row) => `
        <tr>
          <td>${window.ui.escapeHtml(row.date)}</td>
          <td>${Number(row.order_count)}</td>
          <td>${formatMoney(row.gross_sales)}</td>
          <td>${formatMoney(row.refunds)}</td>
          <td><strong>${formatMoney(row.net_sales)}</strong></td>
        </tr>
      `).join('')
      : '<tr><td colspan="5" class="text-muted">No sales for the selected period.</td></tr>';

    document.querySelector('#salesOrderRows').innerHTML = orders.length
      ? orders.map((order) => `
        <tr>
          <td><strong>#${Number(order.id)}</strong></td>
          <td>${window.ui.escapeHtml(order.placed_at ? new Date(order.placed_at).toLocaleString() : '—')}</td>
          <td>${window.ui.escapeHtml(order.customer_name)}</td>
          <td>${window.ui.escapeHtml(order.customer_phone || '—')}</td>
          <td>${window.ui.escapeHtml(order.delivery_address || '—')}</td>
          <td>${order.items.map((item) => `${Number(item.quantity)} × ${window.ui.escapeHtml(item.dish_name)} @ ${formatMoney(item.unit_price)}`).join('<br>')}</td>
          <td>${formatMoney(order.subtotal)}</td>
          <td>${formatMoney(order.gst)}</td>
          <td>${formatMoney(order.delivery_fee)}</td>
          <td><strong>${formatMoney(order.gross_total)}</strong></td>
          <td><strong>${salesStatus(order)}</strong></td>
          <td>${window.ui.escapeHtml(order.payment_status)}${order.payment_reference ? `<br><small>${window.ui.escapeHtml(order.payment_reference)}</small>` : ''}</td>
          <td>${window.ui.escapeHtml(order.refund_status)}${Number(order.refund_amount) ? `<br>${formatMoney(order.refund_amount)}` : ''}</td>
          <td>${window.ui.escapeHtml(order.status)}<br><small>${window.ui.escapeHtml(order.confirmation_status)}</small></td>
        </tr>
      `).join('')
      : '<tr><td colspan="13" class="text-muted">No orders found.</td></tr>';
  }

  dateFilter.addEventListener('change', render);

  document.querySelector('#exportSalesCsv').addEventListener('click', () => {
    if (!ledger) return;
    const orders = filteredOrders();
    const headers = ['Order ID', 'Timestamp', 'Customer', 'Phone', 'Address', 'Items', 'Subtotal', 'GST', 'Delivery fee', 'Gross total', 'Net total', 'Sales status', 'Payment status', 'Refund status', 'Order status', 'Confirmation status'];
    const rows = orders.map((order) => [
      order.id,
      order.placed_at || '',
      order.customer_name,
      order.customer_phone || '',
      order.delivery_address || '',
      order.items.map((item) => `${item.quantity}x ${item.dish_name}`).join(' | '),
      order.subtotal,
      order.gst,
      order.delivery_fee,
      order.gross_total,
      order.net_total,
      salesStatus(order),
      order.payment_status,
      order.refund_status,
      order.status,
      order.confirmation_status,
    ]);
    const escapeCsv = (value) => `"${String(value ?? '').replace(/"/g, '""')}"`;
    const csv = [headers, ...rows].map((row) => row.map(escapeCsv).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `annapoorani-sales-${dateFilter.value || 'all-dates'}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  });

  try {
    ledger = await window.api.apiRequest('/orders/sales/ledger');
    render();
  } catch (error) {
    setStatus(window.ui.sanitizeUserError(error, 'Unable to load sales ledger.'));
  }
});
