const CHECKOUT_DISHES = [
  { name: 'Idli', image: '/assets/images/dishes/IDLI.jpg' },
  { name: 'Dosa', image: '/assets/images/dishes/DOSA.webp' },
  { name: 'Pongal', image: '/assets/images/dishes/PONGAL.jpg' },
  { name: 'Parotta', image: '/assets/images/dishes/PAROTTA.jpg' },
];
let GST_RATE = 0.18;
let DELIVERY_FEE = 0;
let EXTRA_FEES = {};

function formatRupees(value) {
  return `₹${Number(value).toFixed(2)}`;
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  })[character]);
}

function getCheckoutCart() {
  try {
    const cart = JSON.parse(localStorage.getItem('annapooraniCart') || '[]');
    return Array.isArray(cart) ? cart.filter((item) => Number(item.dishId) > 0 && Number(item.quantity) > 0) : [];
  } catch (error) {
    return [];
  }
}

function renderCheckoutItems(items, menuItems) {
  const checkoutItems = document.querySelector('#checkoutItems');
  const summaryCount = document.querySelector('#summaryCount');
  const subtotalEl = document.querySelector('#checkoutSubtotal');
  const gstEl = document.querySelector('#checkoutGst');
  const grandTotalEl = document.querySelector('#checkoutGrandTotal');
  const feesEl = document.querySelector('#checkoutFees');
  const gstLabel = document.querySelector('#gstLabel');
  const totalQuantity = items.reduce((sum, item) => sum + Number(item.quantity), 0);

  summaryCount.textContent = `${totalQuantity} ${totalQuantity === 1 ? 'item' : 'items'}`;
  if (!items.length) {
    checkoutItems.innerHTML = '<div class="empty-state"><h5>Your cart is empty</h5><p>Add a dish from the menu to continue.</p><a class="btn btn-primary" href="/menu.html">Browse menu</a></div>';
    subtotalEl.textContent = formatRupees(0);
    gstEl.textContent = formatRupees(0);
    grandTotalEl.textContent = formatRupees(0);
    if (feesEl) feesEl.textContent = formatRupees(0);
    return;
  }

  let subtotal = 0;
  let pricesReady = true;
  checkoutItems.innerHTML = items.map((item) => {
    const dishName = item.dishName || 'Dish';
    const menuItem = menuItems.find((entry) => Number(entry.dish_id) === Number(item.dishId));
    const unitPrice = menuItem && menuItem.unit_price != null ? Number(menuItem.unit_price) : null;
    const hasPrice = Number.isFinite(unitPrice) && unitPrice > 0;
    if (!hasPrice) pricesReady = false;
    const lineTotal = hasPrice ? unitPrice * Number(item.quantity) : null;
    if (lineTotal != null) subtotal += lineTotal;
    const image = CHECKOUT_DISHES.find((dish) => dish.name.toLowerCase() === dishName.toLowerCase())?.image || '/logo.jpg';
    return `<article class="checkout-item">
      <img src="${image}" alt="${escapeHtml(dishName)}" />
      <div class="checkout-item-copy">
        <strong>${escapeHtml(dishName)}</strong>
        <span>${Number(item.quantity)} × ${hasPrice ? formatRupees(unitPrice) : 'Price unavailable'}</span>
      </div>
      <span class="checkout-item-quantity">${hasPrice ? formatRupees(lineTotal) : '—'}</span>
    </article>`;
  }).join('');

  subtotal = Math.round((subtotal + Number.EPSILON) * 100) / 100;
  const gst = Math.round((subtotal * GST_RATE + Number.EPSILON) * 100) / 100;
  const extraFeeTotal = Math.round((
    DELIVERY_FEE
    + Number(EXTRA_FEES.packing_fee || 0)
    + Number(EXTRA_FEES.service_fee || 0)
  ) * 100 + Number.EPSILON) / 100;
  subtotalEl.textContent = formatRupees(subtotal);
  gstEl.textContent = formatRupees(gst);
  grandTotalEl.textContent = formatRupees(subtotal + gst + extraFeeTotal);
  if (feesEl) feesEl.textContent = formatRupees(extraFeeTotal);
  return pricesReady;
}

function showCheckoutNotice(message) {
  const notice = document.querySelector('#checkoutNotice');
  notice.textContent = message;
  notice.classList.remove('d-none');
}

document.addEventListener('DOMContentLoaded', async () => {
  document.querySelector('#year').textContent = new Date().getFullYear();
  const form = document.querySelector('#checkoutForm');
  const nameInput = document.querySelector('#checkoutName');
  const phoneInput = document.querySelector('#checkoutPhone');
  const emailInput = document.querySelector('#checkoutEmail');
  const notesInput = document.querySelector('#checkoutNotes');
  const addressInput = document.querySelector('#checkoutAddress');
  const policyAcceptedInput = document.querySelector('#checkoutPolicyAccepted');
  const honeypotInput = document.querySelector('#checkoutWebsite');
  const submitButton = document.querySelector('#placeOrderButton');
  const cart = getCheckoutCart();
  let publicOrderingEnabled = false;
  let menuItems = [];

  try {
    const profile = JSON.parse(localStorage.getItem('ck_user') || '{}');
    if (profile.role === 'customer') {
      const profileData = await window.api.apiRequest('/customer/profile');
      if (profileData.profile?.email && emailInput) emailInput.value = profileData.profile.email;
      if (profileData.profile?.name && nameInput) nameInput.value = profileData.profile.name;
      if (profileData.profile?.phone && phoneInput) phoneInput.value = profileData.profile.phone;
      const defaultAddress = (profileData.addresses || []).find((address) => address.is_default) || (profileData.addresses || [])[0];
      if (defaultAddress && addressInput) {
        const formatted = [
          defaultAddress.house_flat,
          defaultAddress.street,
          defaultAddress.area,
          defaultAddress.city,
          defaultAddress.pin_code,
          defaultAddress.landmark,
        ].filter(Boolean).join(', ');
        addressInput.value = formatted;
      }
    }
  } catch (error) {
    // Checkout remains usable with a manually entered address.
  }

  renderCheckoutItems(cart, menuItems);
  submitButton.disabled = true;

  try {
    const settings = await window.api.apiRequest('/settings/public');
    publicOrderingEnabled = settings.public_ordering_enabled === true;
    const configuredGstRate = settings.gst_rate === null || settings.gst_rate === undefined || settings.gst_rate === ''
      ? 18
      : Number(settings.gst_rate);
    GST_RATE = (Number.isFinite(configuredGstRate) ? configuredGstRate : 18) / 100;
    DELIVERY_FEE = Number(settings.delivery_fee || 0);
    EXTRA_FEES = settings.extra_fees || {};
    if (gstLabel) gstLabel.textContent = `GST (${(Number.isFinite(configuredGstRate) ? configuredGstRate : 18).toFixed(2).replace(/\.?0+$/, '')}%)`;
  } catch (error) {
    console.error('Unable to load public ordering configuration', error);
    showCheckoutNotice(window.ui.sanitizeUserError(error, 'Ordering configuration is unavailable. Orders cannot be submitted.'));
  }

  try {
    const menuData = await window.api.apiRequest('/menu/today');
    menuItems = menuData.menu || [];
  } catch (error) {
    showCheckoutNotice(window.ui.sanitizeUserError(error, 'The menu is temporarily unavailable.'));
  }
  let pricesReady = renderCheckoutItems(cart, menuItems);
  let menuIsOpen = menuItems.some((item) => item.status === 'published');
  submitButton.disabled = !cart.length || !publicOrderingEnabled || !pricesReady || !menuIsOpen;
  if (!publicOrderingEnabled) {
    showCheckoutNotice('Online order submission is currently disabled until the business configures its order-confirmation process.');
  } else if (cart.length && !menuIsOpen) {
    showCheckoutNotice('Orders are currently closed. Please check back when the kitchen opens a service.');
  } else if (cart.length && !pricesReady) {
    showCheckoutNotice('One or more dishes no longer have a configured price. Please contact the kitchen.');
  }

  form.addEventListener('input', () => document.querySelector('#checkoutNotice').classList.add('d-none'));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const customerName = nameInput.value.trim();
    const phone = phoneInput.value.trim();
    if (!publicOrderingEnabled) {
      showCheckoutNotice('Order submission is currently disabled until the business configuration is complete.');
      return;
    }
    if (!cart.length) {
      showCheckoutNotice('Your cart is empty. Add a dish before placing an order.');
      return;
    }
    if (!customerName || !phone) {
      showCheckoutNotice('Enter your name and mobile number to continue.');
      return;
    }
    if (!policyAcceptedInput || !policyAcceptedInput.checked) {
      showCheckoutNotice('Accept the published policies before placing an order.');
      return;
    }
    submitButton.disabled = true;
    submitButton.textContent = 'Sending order…';

    try {
      const currentMenuData = await window.api.apiRequest('/menu/today');
      const currentMenuItems = currentMenuData.menu || [];
      const activeMenu = currentMenuItems.find((item) => item.status === 'published');
      if (!activeMenu) {
        throw new Error('Orders are currently closed. Please check back when the kitchen opens a service.');
      }

      const availableDishIds = new Set(currentMenuItems.map((item) => Number(item.dish_id)));
      const unavailableItem = cart.find((item) => !availableDishIds.has(Number(item.dishId)));
      if (unavailableItem) {
        throw new Error(`${unavailableItem.dishName} is no longer on today's menu. Please update your cart.`);
      }
      const priceChanged = cart.some((cartItem) => {
        const displayedItem = menuItems.find((item) => Number(item.dish_id) === Number(cartItem.dishId));
        const currentItem = currentMenuItems.find((item) => Number(item.dish_id) === Number(cartItem.dishId));
        return !displayedItem || !currentItem || currentItem.unit_price == null
          || Number(currentItem.unit_price) !== Number(displayedItem.unit_price);
      });
      if (priceChanged) {
        menuItems = currentMenuItems;
        pricesReady = renderCheckoutItems(cart, menuItems);
        menuIsOpen = menuItems.some((item) => item.status === 'published');
        submitButton.disabled = !cart.length || !publicOrderingEnabled || !pricesReady || !menuIsOpen;
        throw new Error('Menu prices changed. Review the updated total before placing your order.');
      }

      const noteParts = ['Order request submitted; confirmation and payment are not handled by this website.'];
      const orderNotes = notesInput.value.trim();
      if (orderNotes) noteParts.push(`Customer note: ${orderNotes}`);

      const result = await window.api.apiRequest('/orders/public', {
        method: 'POST',
        body: JSON.stringify({
          daily_menu_id: Number(activeMenu.menu_id),
          customer_name: customerName,
          customer_phone: phone,
          customer_email: emailInput ? emailInput.value.trim() || null : null,
          website_url: honeypotInput.value,
          notes: noteParts.join(' | '),
          delivery_address: addressInput ? addressInput.value.trim() : '',
          policy_accepted: policyAcceptedInput ? policyAcceptedInput.checked : false,
          items: cart.map((item) => ({ dish_id: Number(item.dishId), quantity: Number(item.quantity), notes: '' })),
        }),
      });

      localStorage.removeItem('annapooraniCart');
      localStorage.removeItem('annapooraniCheckoutDetails');
      const deliverySummary = Object.entries(result.notification_delivery || {})
        .map(([channel, state]) => `${channel}: ${state.replaceAll('_', ' ')}`)
        .join('; ');
      document.querySelector('#orderSuccessMessage').textContent = `Order request #${result.order_id} has been received. It is not confirmed or charged by this website.${deliverySummary ? ` Order updates — ${deliverySummary}.` : ''}`;
      form.classList.add('d-none');
      document.querySelector('.order-summary').classList.add('d-none');
      document.querySelector('.checkout-heading').classList.add('d-none');
      renderBill(result.bill);
      document.querySelector('#orderSuccess').classList.remove('d-none');
      document.querySelector('#orderSuccess').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (error) {
      showCheckoutNotice(window.ui.sanitizeUserError(error, 'Unable to place the order. Please try again.'));
      submitButton.disabled = !cart.length || !publicOrderingEnabled || !pricesReady || !menuIsOpen;
      submitButton.textContent = 'Check order availability';
    }
  });

  function renderBill(bill) {
    const root = document.querySelector('#orderBill');
    if (!root || !bill) return;
    const esc = window.ui.escapeHtml;
    const money = (value) => (value == null ? '—' : `₹${Number(value).toFixed(2)}`);
    const placed = bill.placed_at ? new Date(bill.placed_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '';
    root.innerHTML = `
      <div class="order-bill-head">
        <div><strong>Sri Annapoorani Veg Delight</strong><small>Order #${Number(bill.order_id)} · ${esc(placed)}</small></div>
        <span class="order-bill-tag">Bill</span>
      </div>
      <div class="order-bill-customer">
        <div><span>Name</span>${esc(bill.customer_name || '')}</div>
        <div><span>Phone</span>${esc(bill.customer_phone || '')}</div>
        ${bill.customer_email ? `<div><span>Email</span>${esc(bill.customer_email)}</div>` : ''}
        <div><span>Delivery address</span>${esc(bill.delivery_address || 'Pickup')}</div>
      </div>
      <table class="table table-sm mb-0">
        <thead><tr><th>Item</th><th class="text-end">Qty</th><th class="text-end">Price</th><th class="text-end">Amount</th></tr></thead>
        <tbody>${(bill.items || []).map((item) => `
          <tr><td>${esc(item.dish_name)}</td><td class="text-end">${Number(item.quantity)}</td>
          <td class="text-end">${money(item.unit_price)}</td><td class="text-end">${money(item.line_total)}</td></tr>`).join('')}</tbody>
        <tfoot>
          <tr><td colspan="3" class="text-end">Subtotal</td><td class="text-end">${money(bill.subtotal)}</td></tr>
          <tr><td colspan="3" class="text-end">GST (${Number(bill.gst_rate_percent ?? 18)}%)</td><td class="text-end">${money(bill.gst)}</td></tr>
          ${Number(bill.delivery_fee) ? `<tr><td colspan="3" class="text-end">Delivery</td><td class="text-end">${money(bill.delivery_fee)}</td></tr>` : ''}
          ${Number(bill.other_fees) ? `<tr><td colspan="3" class="text-end">Other fees</td><td class="text-end">${money(bill.other_fees)}</td></tr>` : ''}
          <tr class="order-bill-total"><td colspan="3" class="text-end">Total payable</td><td class="text-end">${money(bill.total_amount)}</td></tr>
        </tfoot>
      </table>
      <p class="small mb-0 mt-2">Payment is not collected by this website. The kitchen will confirm your order.</p>`;
    root.classList.remove('d-none');
    const printButton = document.querySelector('#printBill');
    if (printButton) {
      printButton.classList.remove('d-none');
      printButton.onclick = () => window.print();
    }
  }

  try {
    const savedDetails = JSON.parse(localStorage.getItem('annapooraniCheckoutDetails') || 'null');
    if (savedDetails) {
      nameInput.value = savedDetails.customerName || nameInput.value;
      phoneInput.value = savedDetails.phone || '';
      if (emailInput) emailInput.value = savedDetails.email || emailInput.value;
      notesInput.value = savedDetails.notes || '';
      if (addressInput) addressInput.value = savedDetails.deliveryAddress || '';
      localStorage.removeItem('annapooraniCheckoutDetails');
    }
  } catch (error) {
    localStorage.removeItem('annapooraniCheckoutDetails');
  }
});