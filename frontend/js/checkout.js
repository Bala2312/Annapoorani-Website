// Checkout: editable cart, add-ons (tick to add), recommended + top items,
// delivery details, "Confirm checkout" -> gold bill + live order tracking.
document.addEventListener('DOMContentLoaded', async () => {
  const $ = (selector) => document.querySelector(selector);
  const cartApi = window.annCart;
  const { esc, money } = cartApi;
  const state = {
    gstRate: 0.18, deliveryFee: 0, extraFees: {}, menu: [], top: [], favorites: [],
    orderingEnabled: false, placing: false, kitchenAddress: '',
    onlinePayment: false, pendingPayment: null,
  };
  const payMethod = () => (document.querySelector('input[name="paymentMethod"]:checked') || {}).value || 'cash';
  const buttonLabel = () => (payMethod() === 'online' ? 'Pay & place order' : 'Confirm checkout');
  document.querySelectorAll('input[name="paymentMethod"]').forEach((input) => input.addEventListener('change', () => {
    state.pendingPayment = null;
    if (!state.placing) $('#placeOrderButton').querySelector('span').textContent = buttonLabel();
  }));
  const year = $('#year');
  if (year) year.textContent = new Date().getFullYear();

  const showNotice = (message) => {
    const notice = $('#checkoutNotice');
    notice.textContent = message;
    notice.classList.toggle('d-none', !message);
  };
  const priceOf = (dishId) => {
    const dish = state.menu.find((entry) => Number(entry.dish_id) === Number(dishId));
    return dish && dish.unit_price != null ? Number(dish.unit_price) : null;
  };
  const menuIsOpen = () => state.menu.some((item) => item.status === 'published');

  // ---------- items ----------
  function renderItems() {
    const cart = cartApi.items();
    const list = $('#checkoutItems');
    const qty = cart.reduce((sum, item) => sum + Number(item.quantity), 0);
    $('#summaryCount').textContent = `${qty} ${qty === 1 ? 'item' : 'items'}`;
    if (!cart.length) {
      list.innerHTML = '<div class="ao-empty"><span aria-hidden="true">🍽️</span><p>Your cart is empty. Add something tasty below or from the menu.</p><a class="ao-btn ao-btn-ghost" href="/menu.html">Browse menu</a></div>';
    } else {
      list.innerHTML = cart.map((item) => {
        const dish = state.menu.find((entry) => Number(entry.dish_id) === Number(item.dishId));
        const price = priceOf(item.dishId);
        return `<article class="ao-line">
          <img src="${esc(cartApi.imageOf(dish, item.dishName))}" alt="" />
          <div class="ao-line-copy">
            <strong>${esc(item.dishName)}</strong>
            <span>${price == null ? '<em class="ao-warn">Not on today\'s menu</em>' : `${money(price)} each`}</span>
          </div>
          <div class="ao-line-end">
            ${cartApi.stepper(item.dishId, item.quantity, item.dishName)}
            <b>${price == null ? '—' : money(price * item.quantity)}</b>
            <button type="button" class="ao-remove" data-remove="${Number(item.dishId)}" aria-label="Remove ${esc(item.dishName)}">Remove</button>
          </div>
        </article>`;
      }).join('');
    }
    renderTotals();
    renderAddons();
    renderRails();
  }

  function renderTotals() {
    const cart = cartApi.items();
    let subtotal = 0;
    let ready = cart.length > 0;
    cart.forEach((item) => {
      const price = priceOf(item.dishId);
      if (price == null) ready = false; else subtotal += price * item.quantity;
    });
    subtotal = Math.round(subtotal * 100) / 100;
    const gst = Math.round(subtotal * state.gstRate * 100) / 100;
    const fees = Math.round((state.deliveryFee + Number(state.extraFees.packing_fee || 0) + Number(state.extraFees.service_fee || 0)) * 100) / 100;
    $('#checkoutSubtotal').textContent = money(subtotal);
    $('#checkoutGst').textContent = money(gst);
    $('#checkoutFees').textContent = money(cart.length ? fees : 0);
    $('#checkoutGrandTotal').textContent = money(cart.length ? subtotal + gst + fees : 0);
    const button = $('#placeOrderButton');
    button.disabled = state.placing || !ready || !state.orderingEnabled || !menuIsOpen();
    if (!state.orderingEnabled) showNotice('Online ordering is switched off by the kitchen right now.');
    else if (cart.length && !menuIsOpen()) showNotice('The kitchen is closed for orders right now. Please check back soon.');
    else if (cart.length && !ready) showNotice('Some items are not on today\'s menu. Remove them to continue.');
    else showNotice('');
  }

  function renderAddons() {
    const inCart = new Map(cartApi.items().map((item) => [Number(item.dishId), item.quantity]));
    const addons = state.menu.filter((dish) => cartApi.isAddon(dish) && dish.unit_price != null);
    $('#addonsPanel').hidden = !addons.length;
    $('#addonList').innerHTML = addons.map((dish) => {
      const id = Number(dish.dish_id);
      const on = inCart.has(id);
      return `<li>
        <label class="ao-addon ${on ? 'is-on' : ''}">
          <span class="ao-veg" aria-hidden="true"></span>
          <span class="ao-addon-name">${esc(dish.dish_name)}${dish.dish_description ? `<small>${esc(dish.dish_description)}</small>` : ''}</span>
          <span class="ao-addon-price">+ ${money(dish.unit_price)}</span>
          <input type="checkbox" data-addon="${id}" data-name="${esc(dish.dish_name)}" ${on ? 'checked' : ''} />
          <span class="ao-check-ui" aria-hidden="true"></span>
        </label>
        ${on ? cartApi.stepper(id, inCart.get(id), dish.dish_name) : ''}
      </li>`;
    }).join('');
  }

  function card(dish, badge) {
    const id = Number(dish.dish_id);
    const qty = cartApi.qtyOf(id);
    return `<article class="ao-card">
      <div class="ao-card-img"><img src="${esc(cartApi.imageOf(dish, dish.dish_name))}" alt="" loading="lazy" />${badge ? `<span class="ao-card-badge">${esc(badge)}</span>` : ''}</div>
      <strong>${esc(dish.dish_name)}</strong>
      <div class="ao-card-foot"><b>${money(dish.unit_price)}</b>
        ${qty ? cartApi.stepper(id, qty, dish.dish_name) : `<button type="button" class="ao-add" data-add="${id}" data-name="${esc(dish.dish_name)}">ADD</button>`}
      </div>
    </article>`;
  }

  function renderRails() {
    const priced = state.menu.filter((dish) => dish.unit_price != null && !cartApi.isAddon(dish));
    const inCart = new Set(cartApi.items().map((item) => Number(item.dishId)));
    const favorites = new Set(state.favorites);
    let reco = priced.filter((dish) => favorites.has(String(dish.dish_name).toLowerCase()) && !inCart.has(Number(dish.dish_id)));
    if (reco.length < 3) reco = reco.concat(priced.filter((dish) => !inCart.has(Number(dish.dish_id)) && !reco.includes(dish)));
    reco = reco.slice(0, 8);
    $('#recommendedPanel').hidden = !reco.length;
    $('#recoRail').innerHTML = reco.map((dish) => card(dish, favorites.has(String(dish.dish_name).toLowerCase()) ? 'Your favourite' : 'Pairs well')).join('');

    const rank = new Map(state.top.map((entry, i) => [Number(entry.dish_id), i]));
    const top = priced.filter((dish) => rank.has(Number(dish.dish_id))).sort((a, b) => rank.get(Number(a.dish_id)) - rank.get(Number(b.dish_id)));
    const list = (top.length ? top : priced).slice(0, 8);
    $('#topPanel').hidden = !list.length;
    $('#topRail').innerHTML = list.map((dish, i) => card(dish, top.length ? `#${i + 1} bestseller` : 'On today')).join('');
  }

  // ---------- events ----------
  window.addEventListener('cart:changed', () => { if (!state.placing) renderItems(); });
  cartApi.wireSteppers($('#checkoutView'));
  $('#checkoutView').addEventListener('click', (event) => {
    const remove = event.target.closest('[data-remove]');
    if (remove) cartApi.remove(Number(remove.dataset.remove));
    const addButton = event.target.closest('[data-add]');
    if (addButton) cartApi.add(Number(addButton.dataset.add), addButton.dataset.name, 1);
    const rail = event.target.closest('[data-rail]');
    if (rail) {
      const el = document.getElementById(rail.dataset.rail);
      el.scrollBy({ left: Number(rail.dataset.dir) * Math.max(220, el.clientWidth * 0.8), behavior: 'smooth' });
    }
  });
  $('#addonList').addEventListener('change', (event) => {
    const box = event.target.closest('[data-addon]');
    if (!box) return;
    if (box.checked) cartApi.add(Number(box.dataset.addon), box.dataset.name, 1);
    else cartApi.remove(Number(box.dataset.addon));
  });

  // ---------- delivery details ----------
  const fields = { name: $('#checkoutName'), phone: $('#checkoutPhone'), email: $('#checkoutEmail'), address: $('#checkoutAddress') };
  function renderDetails() {
    const ok = fields.name.value.trim() && fields.phone.value.trim() && fields.address.value.trim();
    $('#detailsSummary').innerHTML = ok
      ? `<span class="ao-pin" aria-hidden="true">📍</span><div><b>${esc(fields.name.value.trim())}</b> · ${esc(fields.phone.value.trim())}<br>${esc(fields.address.value.trim())}</div>`
      : '<div>Add your name, phone and delivery address.</div>';
    if (!ok) toggleDetails(true);
  }
  function toggleDetails(open) {
    $('#detailsForm').classList.toggle('d-none', !open);
    $('#editDetailsBtn').setAttribute('aria-expanded', String(open));
    $('#editDetailsBtn').textContent = open ? 'Done' : 'Edit';
  }
  $('#editDetailsBtn').addEventListener('click', () => {
    const open = $('#detailsForm').classList.contains('d-none');
    toggleDetails(open);
    if (!open) renderDetails();
  });
  Object.values(fields).forEach((input) => input.addEventListener('change', renderDetails));

  // ---------- load ----------
  renderItems();
  const loads = await Promise.allSettled([
    window.api.apiRequest('/auth/session'),
    window.api.apiRequest(`/settings/public?fresh=${Date.now()}`),
    cartApi.menu(true),
    window.api.apiRequest('/menu/top'),
  ]);
  const [session, settings, menu, top] = loads;
  if (session.status !== 'fulfilled' || !session.value.user) {
    localStorage.removeItem('ck_user');
    window.location.replace(`/signup.html?next=${encodeURIComponent('/checkout.html')}`);
    return;
  }
  const user = session.value.user;
  if (user.role === 'customer') {
    try {
      const data = await window.api.apiRequest('/customer/profile');
      const profile = data.profile || {};
      fields.name.value = profile.name || '';
      fields.phone.value = profile.phone || '';
      fields.email.value = profile.email || '';
      state.favorites = (profile.favorite_dishes || []).map((name) => String(name).toLowerCase());
      const address = (data.addresses || []).find((a) => a.is_default) || (data.addresses || [])[0];
      if (address) {
        fields.address.value = [address.house_flat, address.street, address.area, address.city, address.pin_code]
          .filter(Boolean).join(', ') + (address.landmark ? ` (near ${address.landmark})` : '')
          + (address.delivery_instructions ? `. ${address.delivery_instructions}` : '');
      }
    } catch (error) { /* customer can type details */ }
  } else {
    fields.name.value = user.name || '';
  }
  renderDetails();
  if (settings.status === 'fulfilled') {
    const s = settings.value;
    state.orderingEnabled = s.public_ordering_enabled === true;
    const rate = s.gst_rate == null || s.gst_rate === '' ? 18 : Number(s.gst_rate);
    state.gstRate = (Number.isFinite(rate) ? rate : 18) / 100;
    $('#gstLabel').textContent = `GST (${(state.gstRate * 100).toFixed(2).replace(/\.?0+$/, '')}%)`;
    state.deliveryFee = Number(s.delivery_fee || 0);
    state.extraFees = s.extra_fees || {};
    state.kitchenAddress = s.kitchen_address || '';
    state.onlinePayment = s.online_payment === true;
    if (state.onlinePayment) {
      const online = document.querySelector('[data-pay-option="online"]');
      online.classList.remove('d-none');
      online.querySelector('input').checked = true;
      $('#placeOrderButton').querySelector('span').textContent = buttonLabel();
    }
  } else {
    showNotice('Ordering settings could not be loaded. Please refresh the page.');
  }
  state.menu = menu.status === 'fulfilled' ? menu.value : [];
  state.top = top.status === 'fulfilled' ? top.value.top || [] : [];
  renderItems();

  // While the kitchen is closed, keep checking so the page unlocks by itself
  // the moment the kitchen presses "Open service" (no reload needed).
  let opened = false;
  window.api.livePoll(async () => {
    if (opened || state.placing || !$('#orderSuccess').classList.contains('d-none')) return;
    if (state.orderingEnabled && menuIsOpen()) return;
    const [freshSettings, freshMenu] = await Promise.all([
      window.api.apiRequest(`/settings/public?fresh=${Date.now()}`),
      cartApi.menu(true),
    ]);
    state.orderingEnabled = freshSettings.public_ordering_enabled === true;
    state.menu = freshMenu;
    if (state.orderingEnabled && menuIsOpen()) opened = true;
    renderItems();
  }, 15000);

  // ---------- confirm checkout ----------
  $('#checkoutForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const cart = cartApi.items();
    const name = fields.name.value.trim();
    const phone = fields.phone.value.trim();
    const address = fields.address.value.trim();
    if (!cart.length) { showNotice('Your cart is empty.'); return; }
    if (!name || !phone || !address) {
      toggleDetails(true);
      showNotice('Add your name, phone and delivery address.');
      (!name ? fields.name : !phone ? fields.phone : fields.address).focus();
      return;
    }
    if (!$('#checkoutPolicyAccepted').checked) {
      showNotice('Please tick the box to accept the policies.');
      $('#checkoutPolicyAccepted').focus();
      return;
    }
    const button = $('#placeOrderButton');
    state.placing = true;
    button.disabled = true;
    button.classList.add('is-busy');
    button.querySelector('span').textContent = payMethod() === 'online' ? 'Opening payment…' : 'Confirming…';
    if (state.pendingPayment) {
      await collectPayment(state.pendingPayment);
      return;
    }
    try {
      const fresh = await cartApi.menu(true);
      const active = fresh.find((item) => item.status === 'published');
      if (!active) throw new Error('The kitchen just closed for orders. Please check back soon.');
      const changed = cart.some((item) => {
        const now = fresh.find((dish) => Number(dish.dish_id) === Number(item.dishId));
        return !now || now.unit_price == null || Number(now.unit_price) !== priceOf(item.dishId);
      });
      if (changed) {
        state.menu = fresh;
        throw new Error('Prices or availability just changed. Please check the updated total.');
      }
      const note = $('#checkoutNotes').value.trim();
      const result = await window.api.apiRequest('/orders/public', {
        method: 'POST',
        body: JSON.stringify({
          daily_menu_id: Number(active.menu_id),
          customer_name: name,
          customer_phone: phone,
          customer_email: fields.email.value.trim() || null,
          website_url: $('#checkoutWebsite').value,
          notes: ['Order request submitted via website.', note ? `Customer note: ${note}` : ''].filter(Boolean).join(' | '),
          delivery_address: address,
          policy_accepted: true,
          payment_method: payMethod(),
          items: cart.map((item) => ({ dish_id: Number(item.dishId), quantity: Number(item.quantity), notes: '' })),
        }),
      });
      if (result.payment_required) {
        state.pendingPayment = { orderId: result.order_id, payToken: result.pay_token };
        await collectPayment(state.pendingPayment);
        return;
      }
      localStorage.removeItem('annapooraniCart');
      cartApi.save([]);
      showSuccess(result);
    } catch (error) {
      resetButton(window.ui.sanitizeUserError(error, 'Unable to place the order. Please try again.'));
    }
  });

  function resetButton(message) {
    const button = $('#placeOrderButton');
    state.placing = false;
    button.classList.remove('is-busy');
    button.querySelector('span').textContent = state.pendingPayment ? 'Try payment again' : buttonLabel();
    renderTotals();
    if (message) showNotice(message);
  }

  // A changed cart needs a fresh order (the unpaid one simply expires).
  window.addEventListener('cart:changed', () => { state.pendingPayment = null; });

  // ---------- Razorpay ----------
  let razorpayLoading = null;
  function loadRazorpay() {
    if (window.Razorpay) return Promise.resolve();
    if (!razorpayLoading) {
      razorpayLoading = new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'https://checkout.razorpay.com/v1/checkout.js';
        script.onload = () => resolve();
        script.onerror = () => { razorpayLoading = null; reject(new Error('Could not load the payment window. Check your internet and try again.')); };
        document.head.appendChild(script);
      });
    }
    return razorpayLoading;
  }

  async function collectPayment(pending) {
    try {
      const [details] = await Promise.all([
        window.api.apiRequest('/payments/razorpay/order', {
          method: 'POST',
          body: JSON.stringify({ order_id: pending.orderId, pay_token: pending.payToken }),
        }),
        loadRazorpay(),
      ]);
      const outcome = await new Promise((resolve) => {
        const checkout = new window.Razorpay({
          key: details.key_id,
          order_id: details.razorpay_order_id,
          amount: details.amount,
          currency: details.currency,
          name: 'Sri Annapoorani Veg Delight',
          description: `Order #${details.order_id}`,
          image: `${window.location.origin}/logo.jpg`,
          prefill: { name: details.name, email: details.email, contact: details.contact },
          notes: { order_id: String(details.order_id) },
          theme: { color: '#0b4527' },
          handler: (response) => resolve({ paid: true, response }),
          modal: { ondismiss: () => resolve({ paid: false }) },
        });
        checkout.on('payment.failed', (failure) => {
          const reason = failure && failure.error && failure.error.description;
          showNotice(`Payment failed${reason ? `: ${reason}` : ''}. You can try again.`);
        });
        checkout.open();
      });
      if (!outcome.paid) {
        resetButton('Payment was not completed. Your order is saved for 30 minutes; press "Try payment again" to pay.');
        return;
      }
      $('#placeOrderButton').querySelector('span').textContent = 'Confirming payment…';
      const verified = await window.api.apiRequest('/payments/razorpay/verify', {
        method: 'POST',
        body: JSON.stringify({
          order_id: pending.orderId,
          pay_token: pending.payToken,
          razorpay_order_id: outcome.response.razorpay_order_id,
          razorpay_payment_id: outcome.response.razorpay_payment_id,
          razorpay_signature: outcome.response.razorpay_signature,
        }),
      });
      state.pendingPayment = null;
      localStorage.removeItem('annapooraniCart');
      cartApi.save([]);
      showSuccess({ order_id: verified.order_id, status: verified.status, bill: { ...verified.bill, payment_status: 'paid' } });
    } catch (error) {
      resetButton(window.ui.sanitizeUserError(error, 'The payment could not be started. Please try again.'));
    }
  }

  function showSuccess(result) {
    const bill = { kitchen_address: state.kitchenAddress, ...result.bill };
    $('#checkoutView').classList.add('d-none');
    $('#orderSuccess').classList.remove('d-none');
    $('#orderBill').innerHTML = window.orderTracker.billHtml(bill);
    $('#orderTracker').innerHTML = window.orderTracker.trackerHtml({ id: result.order_id, status: result.status || 'placed' });
    $('#printBill').addEventListener('click', () => window.print());
    window.scrollTo({ top: 0, behavior: 'smooth' });
    if (user.role === 'customer') {
      window.orderTracker.follow(result.order_id, $('#orderTracker')).catch(() => {});
    }
  }
});
