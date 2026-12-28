// Live order tracker + gold bill, shared by checkout (right after ordering) and My Orders.
(function () {
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const money = (value) => (value == null ? '—' : `₹${Number(value).toFixed(2)}`);

  // status -> stage shown to the customer
  const STAGES = [
    { key: 'received', title: 'Order received', line: 'Order received… cooooking soon!', sub: 'The kitchen has your order and will accept it in a moment.' },
    { key: 'cooking', title: 'Cooking', line: 'Your feast is being hand-crafted 🔥', sub: 'Our chefs are stirring, tempering and plating your order fresh.' },
    { key: 'out', title: 'Out for delivery', line: 'Out for delivery: hunger solved in 10 mins 🛵', sub: 'Packed hot and on its way to you. Keep your plate ready!' },
    { key: 'delivered', title: 'Delivered', line: 'Delivered. Enjoy every bite! 💛', sub: 'Thank you for eating with Sri Annapoorani.' },
  ];
  function stageOf(status) {
    if (['confirmed', 'preparing', 'ready'].includes(status)) return 1;
    if (status === 'out_for_delivery') return 2;
    if (['delivered', 'fulfilled'].includes(status)) return 3;
    return 0; // placed, included_in_batch
  }

  function trackerHtml(order) {
    if (order.status === 'cancelled') {
      return `<section class="ot ot-cancelled" data-order="${Number(order.id)}"><div class="ot-head"><span class="ot-id">Order #${Number(order.id)}</span></div>
        <h3 class="ot-line">This order was cancelled.</h3><p class="ot-sub">If you paid, the kitchen will arrange your refund.</p></section>`;
    }
    if (order.status === 'payment_pending') {
      return `<section class="ot ot-cancelled" data-order="${Number(order.id)}"><div class="ot-head"><span class="ot-id">Order #${Number(order.id)}</span></div>
        <h3 class="ot-line">Waiting for your online payment.</h3><p class="ot-sub">The kitchen gets this order once the payment succeeds. Unpaid orders are dropped after 30 minutes.</p></section>`;
    }
    const stage = stageOf(order.status);
    const info = STAGES[stage];
    return `<section class="ot ot-stage-${stage}" data-order="${Number(order.id)}">
      <div class="ot-head"><span class="ot-id">Order #${Number(order.id)}</span><span class="live-indicator" data-live-indicator role="status"><span class="live-dot" aria-hidden="true"></span><span data-live-label>Live</span></span></div>
      <div class="ot-scene" aria-hidden="true">
        ${stage === 0 ? '<div class="ot-bell"><i></i></div><div class="ot-ticket"><span></span><span></span><span></span></div>' : ''}
        ${stage === 1 ? '<div class="ot-pot"><i class="ot-steam"></i><i class="ot-steam"></i><i class="ot-steam"></i><b class="ot-ladle"></b></div><div class="ot-flames"><i></i><i></i><i></i></div>' : ''}
        ${stage === 2 ? '<div class="ot-road"><div class="ot-scooter"><span class="ot-box"></span><span class="ot-wheel"></span><span class="ot-wheel ot-wheel-2"></span></div></div><div class="ot-timer"><b>10</b><small>mins</small></div>' : ''}
        ${stage === 3 ? '<div class="ot-plate"><img src="/logo.jpg" alt="" /></div>' : ''}
      </div>
      <h3 class="ot-line">${esc(info.line)}</h3>
      <p class="ot-sub">${esc(info.sub)}</p>
      <ol class="ot-steps">${STAGES.map((s, i) => `<li class="${i < stage ? 'is-done' : ''} ${i === stage ? 'is-now' : ''}"><i></i><span>${esc(s.title)}</span></li>`).join('')}</ol>
    </section>`;
  }

  function paymentText(order) {
    if (order.payment_status === 'paid') return order.payment_provider === 'razorpay' ? 'paid online' : 'paid';
    if (order.payment_provider === 'upi') return 'UPI on delivery';
    if (order.payment_provider === 'razorpay') return 'online payment pending';
    return 'cash on delivery';
  }
  function billHtml(bill) {
    const placed = bill.placed_at ? new Date(bill.placed_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '';
    return `
      <div class="ao-bill-sheet">
        <header class="ao-bill-top">
          <img src="/logo.jpg" alt="Sri Annapoorani Veg Delight" width="76" height="76" />
          <div>
            <strong>Sri Annapoorani Veg Delight</strong>
            <small>TASTE OF HOME IN EVERY BITE</small>
          </div>
          <span class="ao-bill-no"><small>Order</small>#${Number(bill.order_id)}</span>
        </header>
        <div class="ao-bill-meta"><span>${esc(placed)}</span><span>Payment: ${esc(paymentText(bill))}</span></div>
        <div class="ao-bill-cols">
          <section>
            <h4>Delivering to</h4>
            <p><b>${esc(bill.customer_name || '')}</b><br>${esc(bill.customer_phone || '')}${bill.customer_email ? `<br>${esc(bill.customer_email)}` : ''}</p>
            <p>${esc(bill.delivery_address || 'Pickup at the kitchen')}</p>
            <h4>From our kitchen</h4>
            <p>${esc(bill.kitchen_address || 'Sri Annapoorani Veg Delight kitchen')}${bill.kitchen_phone ? `<br>${esc(bill.kitchen_phone)}` : ''}${bill.fssai_number ? `<br>FSSAI Reg. No. ${esc(bill.fssai_number)}` : ''}</p>
          </section>
          <section>
            <h4>Your order</h4>
            <table class="ao-bill-table">
              <tbody>${(bill.items || []).map((item) => `
                <tr><td>${esc(item.dish_name)}<small>${Number(item.quantity)} × ${money(item.unit_price)}</small></td><td>${money(item.line_total)}</td></tr>`).join('')}
              </tbody>
              <tfoot>
                <tr><td>Item total</td><td>${money(bill.subtotal)}</td></tr>
                <tr><td>GST (${Number(bill.gst_rate_percent ?? 18)}%)</td><td>${money(bill.gst)}</td></tr>
                ${Number(bill.delivery_fee) ? `<tr><td>Delivery</td><td>${money(bill.delivery_fee)}</td></tr>` : ''}
                ${Number(bill.other_fees) ? `<tr><td>Packing &amp; other</td><td>${money(bill.other_fees)}</td></tr>` : ''}
                <tr class="ao-bill-grand"><td>Total to pay</td><td>${money(bill.total_amount)}</td></tr>
              </tfoot>
            </table>
          </section>
        </div>
        <footer class="ao-bill-foot">Thank you! Made fresh with love, the way home makes it.</footer>
      </div>`;
  }

  // Poll /orders/mine and keep the tracker for one order up to date.
  function follow(orderId, mount) {
    let last = '';
    const run = async () => {
      const data = await window.api.apiRequest('/orders/mine');
      const order = (data.orders || []).find((o) => Number(o.id) === Number(orderId));
      if (!order) return;
      if (order.status === last) return;
      if (last) window.ui.showToast(`Order #${order.id}: ${STAGES[stageOf(order.status)].title}`, 'success');
      last = order.status;
      mount.innerHTML = trackerHtml(order);
    };
    return run().then(() => window.api.livePoll(run, 8000));
  }

  window.orderTracker = { trackerHtml, billHtml, follow, stageOf };
})();
