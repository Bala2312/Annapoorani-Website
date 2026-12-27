// Shared cart for the customer pages: storage, the slide-in cart drawer
// (change quantities, remove, quick add-ons) and helpers used by checkout.
(function () {
  const KEY = 'annapooraniCart';
  const FALLBACK_IMAGES = {
    idli: '/assets/images/dishes/IDLI.jpg',
    dosa: '/assets/images/dishes/DOSA.webp',
    pongal: '/assets/images/dishes/PONGAL.jpg',
    parotta: '/assets/images/dishes/PAROTTA.jpg',
  };
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const money = (value) => `₹${Number(value || 0).toFixed(2).replace(/\.00$/, '')}`;
  let menuPromise = null;

  function items() {
    try {
      const stored = JSON.parse(localStorage.getItem(KEY) || '[]');
      return Array.isArray(stored) ? stored.filter((item) => Number(item.dishId) > 0 && Number(item.quantity) > 0) : [];
    } catch (error) {
      return [];
    }
  }
  function save(next) {
    localStorage.setItem(KEY, JSON.stringify(next));
    announce(next);
  }
  function announce(next) {
    const count = next.reduce((sum, item) => sum + Number(item.quantity || 0), 0);
    document.querySelectorAll('.cart-count').forEach((badge) => {
      badge.textContent = String(count);
      badge.style.display = count > 0 ? 'inline-block' : 'none';
      badge.classList.remove('cx-bump');
      void badge.offsetWidth;
      badge.classList.add('cx-bump');
    });
    window.dispatchEvent(new CustomEvent('cart:changed', { detail: next }));
  }
  // Another tab changed the cart: show the same items here before the customer pays.
  window.addEventListener('storage', (event) => {
    if (event.key === KEY || event.key === null) announce(items());
  });
  function add(dishId, dishName, quantity = 1) {
    const next = items();
    const found = next.find((item) => Number(item.dishId) === Number(dishId));
    if (found) found.quantity = Math.min(50, Number(found.quantity) + quantity);
    else next.push({ dishId: Number(dishId), dishName, quantity });
    save(next);
  }
  function setQty(dishId, quantity) {
    let next = items();
    const found = next.find((item) => Number(item.dishId) === Number(dishId));
    if (!found) return;
    found.quantity = Math.min(50, Math.max(0, Number(quantity)));
    next = next.filter((item) => item.quantity > 0);
    save(next);
  }
  const remove = (dishId) => setQty(dishId, 0);
  const qtyOf = (dishId) => (items().find((item) => Number(item.dishId) === Number(dishId)) || {}).quantity || 0;

  function menu(force = false) {
    if (!menuPromise || force) {
      menuPromise = window.api.apiRequest(force ? `/menu/today?fresh=${Date.now()}` : '/menu/today').then((data) => data.menu || []).catch(() => []);
    }
    return menuPromise;
  }
  // Dishes that match the allergies saved in the customer's profile: { dishId: ['peanut'] }
  let warningsPromise = null;
  function allergyWarnings() {
    if (!warningsPromise) {
      let role = '';
      try { role = JSON.parse(localStorage.getItem('ck_user') || '{}').role; } catch (error) { /* signed out */ }
      warningsPromise = role === 'customer'
        ? window.api.apiRequest('/customer/allergy-warnings').then((data) => data.warnings || {}).catch(() => { warningsPromise = null; return {}; })
        : Promise.resolve({});
    }
    return warningsPromise;
  }
  const allergyNote = (warnings, dishId) => {
    const found = warnings[String(dishId)];
    return found && found.length ? `<em class="ao-allergy">⚠ Allergy alert: ${esc(found.join(', '))}</em>` : '';
  };
  const isAddon = (dish) => /add[\s-]?on|extra|side/i.test(String(dish && dish.menu_label || ''));
  const imageOf = (dish, name) => (dish && dish.image_url) || FALLBACK_IMAGES[String(name || '').trim().toLowerCase()] || '/logo.jpg';

  // ---------- quantity stepper (shared markup) ----------
  function stepper(dishId, quantity, name) {
    return `<div class="ao-stepper" data-stepper="${Number(dishId)}">
      <button type="button" data-step="-1" aria-label="One less ${esc(name)}">${quantity <= 1 ? '<span class="ao-bin" aria-hidden="true"></span>' : '&minus;'}</button>
      <output aria-live="polite">${Number(quantity)}</output>
      <button type="button" data-step="1" aria-label="One more ${esc(name)}">+</button>
    </div>`;
  }
  function wireSteppers(root) {
    root.addEventListener('click', (event) => {
      const button = event.target.closest('[data-step]');
      if (!button) return;
      const holder = button.closest('[data-stepper]');
      const dishId = Number(holder.dataset.stepper);
      setQty(dishId, qtyOf(dishId) + Number(button.dataset.step));
    });
  }

  // ---------- drawer ----------
  let drawer = null;
  function buildDrawer() {
    drawer = document.createElement('div');
    drawer.className = 'ao-drawer';
    drawer.setAttribute('aria-hidden', 'true');
    drawer.innerHTML = `
      <div class="ao-drawer-backdrop" data-close></div>
      <aside class="ao-drawer-panel" role="dialog" aria-modal="true" aria-labelledby="aoDrawerTitle">
        <header class="ao-drawer-head">
          <div><span class="ao-kicker">Your cart</span><h2 id="aoDrawerTitle">Your order</h2></div>
          <button type="button" class="ao-close" data-close aria-label="Close cart">&times;</button>
        </header>
        <div class="ao-drawer-body">
          <div data-drawer-items></div>
          <section class="ao-drawer-addons" data-drawer-addons></section>
        </div>
        <footer class="ao-drawer-foot">
          <div class="ao-drawer-total"><span>Item total</span><strong data-drawer-total>₹0</strong></div>
          <a class="ao-btn ao-btn-gold" href="/checkout.html" data-drawer-checkout>Go to checkout</a>
        </footer>
      </aside>`;
    document.body.appendChild(drawer);
    drawer.addEventListener('click', (event) => {
      if (event.target.closest('[data-close]')) close();
      const addButton = event.target.closest('[data-add-dish]');
      if (addButton) add(Number(addButton.dataset.addDish), addButton.dataset.dishName, 1);
    });
    document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && drawer.classList.contains('is-open')) close(); });
    wireSteppers(drawer);
    window.addEventListener('cart:changed', () => { if (drawer.classList.contains('is-open')) render(); });
  }
  async function render() {
    const list = drawer.querySelector('[data-drawer-items]');
    const addons = drawer.querySelector('[data-drawer-addons]');
    const cart = items();
    const [menuItems, warnings] = await Promise.all([menu(), allergyWarnings()]);
    const byId = new Map(menuItems.map((dish) => [Number(dish.dish_id), dish]));
    let total = 0;
    list.innerHTML = cart.length ? cart.map((item) => {
      const dish = byId.get(Number(item.dishId));
      const price = dish && dish.unit_price != null ? Number(dish.unit_price) : null;
      if (price != null) total += price * item.quantity;
      return `<article class="ao-line">
        <img src="${esc(imageOf(dish, item.dishName))}" alt="" />
        <div class="ao-line-copy"><strong>${esc(item.dishName)}</strong><span>${price == null ? 'Not on today\'s menu' : `${money(price)} each`}</span>${allergyNote(warnings, item.dishId)}</div>
        <div class="ao-line-end">${stepper(item.dishId, item.quantity, item.dishName)}<b>${price == null ? '—' : money(price * item.quantity)}</b></div>
      </article>`;
    }).join('') : '<div class="ao-empty"><span aria-hidden="true">🍽️</span><p>Your cart is empty.</p><a href="/menu.html" class="ao-btn ao-btn-ghost">Browse the menu</a></div>';
    const inCart = new Set(cart.map((item) => Number(item.dishId)));
    const extras = menuItems.filter((dish) => isAddon(dish) && dish.unit_price != null && !inCart.has(Number(dish.dish_id)) && !warnings[String(dish.dish_id)]).slice(0, 6);
    addons.innerHTML = cart.length && extras.length ? `<h3>Make it a feast</h3><div class="ao-quick">${extras.map((dish) => `
      <button type="button" class="ao-quick-item" data-add-dish="${Number(dish.dish_id)}" data-dish-name="${esc(dish.dish_name)}">
        <span>${esc(dish.dish_name)}</span><b>+ ${money(dish.unit_price)}</b></button>`).join('')}</div>` : '';
    drawer.querySelector('[data-drawer-total]').textContent = money(total);
    drawer.querySelector('[data-drawer-checkout]').classList.toggle('is-disabled', !cart.length);
  }
  let lastFocus = null;
  function open() {
    if (!drawer) buildDrawer();
    lastFocus = document.activeElement;
    render();
    drawer.classList.add('is-open');
    drawer.setAttribute('aria-hidden', 'false');
    document.body.classList.add('ao-locked');
    window.setTimeout(() => drawer.querySelector('.ao-close').focus(), 50);
  }
  function close() {
    drawer.classList.remove('is-open');
    drawer.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('ao-locked');
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  window.annCart = { items, save, add, setQty, remove, qtyOf, menu, isAddon, imageOf, allergyWarnings, allergyNote, stepper, wireSteppers, money, esc, openDrawer: open, closeDrawer: () => drawer && close() };

  document.addEventListener('DOMContentLoaded', () => {
    // Every cart button in the header opens the drawer instead of jumping away.
    document.addEventListener('click', (event) => {
      const link = event.target.closest('.public-nav .cart-indicator');
      if (!link || link.getAttribute('href') === '/pages/my-orders.html') return;
      event.preventDefault();
      event.stopImmediatePropagation();
      open();
    }, true);
    save(items());
  });
})();
