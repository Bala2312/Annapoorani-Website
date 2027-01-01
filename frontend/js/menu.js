const FALLBACK_DISHES = [
  {
    id: 1,
    name: 'Idli',
    image: '/assets/images/dishes/IDLI.jpg',
    description: 'Soft, fluffy rice-lentil cakes served with fresh chutney and sambar.',
    category: 'Breakfast'
  },
  {
    id: 2,
    name: 'Dosa',
    image: '/assets/images/dishes/DOSA.webp',
    description: 'Golden, crisp South Indian crepes prepared with traditional batter and care.',
    category: 'Classic'
  },
  {
    id: 3,
    name: 'Pongal',
    image: '/assets/images/dishes/PONGAL.jpg',
    description: 'A comforting rice-lentil preparation tempered with pepper, cumin and ghee.',
    category: 'Comfort'
  },
  {
    id: 4,
    name: 'Parotta',
    image: '/assets/images/dishes/PAROTTA.jpg',
    description: 'Layered, rich and satisfying — perfectly paired with house-made curries.',
    category: 'Flaky'
  }
];

let cart = [];
let currentMenuLocked = false;
let recommendedDishNames = new Set();

try {
  const storedCart = JSON.parse(localStorage.getItem('annapooraniCart') || '[]');
  cart = Array.isArray(storedCart) ? storedCart : [];
} catch (error) {
  localStorage.removeItem('annapooraniCart');
}

function escapeHtml(value = '') {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  })[character]);
}

function normalizeDishName(name = '') {
  return String(name).trim().toLowerCase();
}

function getDishLookupMap(items = []) {
  return items.reduce((acc, item) => {
    const name = item && (item.dish_name || item.name || item.title || '');
    if (name) acc[normalizeDishName(name)] = item;
    return acc;
  }, {});
}

function updateCartCount() {
  const cartCountEl = document.querySelector('.cart-count');
  if (cartCountEl) {
    const totalItems = cart.reduce((sum, item) => sum + Number(item.quantity || 0), 0);
    cartCountEl.textContent = totalItems;
    cartCountEl.style.display = totalItems > 0 ? 'inline-block' : 'none';
  }
}

function saveCart() {
  localStorage.setItem('annapooraniCart', JSON.stringify(cart));
  updateCartCount();
}

function addToCart(dishId, dishName, quantity = 1) {
  if (window.annCart) {
    window.annCart.add(dishId, dishName, quantity);
    cart = window.annCart.items();
    if (window.ui && window.ui.showToast) window.ui.showToast(`${dishName} added to cart`, 'success');
    return;
  }
  const existingItem = cart.find(item => Number(item.dishId) === Number(dishId));
  if (existingItem) {
    existingItem.quantity += quantity;
  } else {
    cart.push({ dishId: Number(dishId), dishName, quantity });
  }
  saveCart();
  if (window.ui && window.ui.showToast) {
    window.ui.showToast(`${dishName} added to cart`, 'success');
  }
}

function renderMenuGrid(items = []) {
  const menuGrid = document.querySelector('#menuGrid');
  if (!menuGrid) return;

  if (!items.length) {
    menuGrid.innerHTML = '<div class="empty-state"><h3>No menu is open yet</h3><p>Please check back after the kitchen publishes today\'s menu.</p></div>';
    return;
  }

  menuGrid.innerHTML = items.map((dish) => {
    const dishName = dish.dish_name || dish.name || 'Dish';
    const dishId = dish.dish_id || dish.id || 0;
    const presentation = FALLBACK_DISHES.find((item) => normalizeDishName(item.name) === normalizeDishName(dishName));
    const image = dish.image_url || presentation?.image || '/logo.jpg';
    const description = escapeHtml(dish.dish_description || presentation?.description || 'Freshly prepared vegetarian comfort food from the Sri Annapoorani kitchen.');
    const category = dish.menu_label || '';
    const price = Number(dish.unit_price);
    const hasPrice = Number.isFinite(price) && price > 0;
    const isRecommended = recommendedDishNames.has(normalizeDishName(dishName));

    return `
      <article class="food-card">
        <img src="${escapeHtml(image)}" alt="${escapeHtml(dishName)}" />
        <div class="food-card-body">
          ${category ? `<div class="category-pill">${escapeHtml(category)}</div>` : ''}
          ${isRecommended ? '<div class="category-pill" style="margin-left:0.35rem;background:#fff7d6;color:#7a5b12;">Recommended for you</div>' : ''}
          <h3 class="food-card-title">${escapeHtml(dishName)}</h3>
          <p class="food-card-copy">${description}</p>
          <div class="food-card-meta">
            <strong>${hasPrice ? `₹${price.toFixed(2)} per item` : 'Price unavailable'}</strong>
            <button class="btn btn-primary" data-dish-id="${Number(dishId)}" data-dish-name="${escapeHtml(dishName)}" ${currentMenuLocked || !hasPrice ? 'disabled' : ''}>${currentMenuLocked ? 'Orders closed' : hasPrice ? 'Add to Order' : 'Price unavailable'}</button>
          </div>
        </div>
      </article>
    `;
  }).join('');

  menuGrid.querySelectorAll('[data-dish-id]').forEach((button) => {
    button.addEventListener('click', () => {
      const dishId = Number(button.dataset.dishId);
      const dishName = button.dataset.dishName || 'Dish';
      if (!dishId) {
        window.ui.showToast('This dish is not yet available in the live menu.', 'warning');
        return;
      }
      addToCart(dishId, dishName, 1);
    });
  });
}

async function initializeMenu() {
  const menuGrid = document.querySelector('#menuGrid');
  if (!menuGrid) return;

  try {
    const menuData = await window.api.apiRequest('/menu/today');
    let allergyWarnings = {};
    let favoriteNames = [];
    try {
      const profile = JSON.parse(localStorage.getItem('ck_user') || '{}');
      if (profile.role === 'customer') {
        const warningData = await window.api.apiRequest('/customer/allergy-warnings');
        allergyWarnings = warningData.warnings || {};
        const profileData = await window.api.apiRequest('/customer/profile');
        favoriteNames = (profileData.profile?.favorite_dishes || []).map(normalizeDishName);
      }
    } catch (error) {
      allergyWarnings = {};
      favoriteNames = [];
    }
    recommendedDishNames = new Set(favoriteNames);
    const items = (menuData.menu || []).map((item) => ({
      dish_id: item.dish_id,
      dish_name: item.dish_name,
      id: item.dish_id,
      status: item.status,
      image_url: item.image_url,
      dish_description: item.dish_description,
      menu_label: item.menu_label,
      unit_price: item.unit_price
    }));

    currentMenuLocked = items.some((item) => item.status === 'locked');
    const originalRenderMenuGrid = renderMenuGrid;
    renderMenuGrid(items);
    if (Object.keys(allergyWarnings).length) {
      document.querySelectorAll('#menuGrid [data-dish-id]').forEach((button) => {
        const dishId = String(button.dataset.dishId);
        if (!allergyWarnings[dishId]) return;
        const card = button.closest('.food-card');
        if (!card) return;
        const warning = document.createElement('p');
        warning.className = 'ao-allergy mb-2';
        warning.textContent = `⚠ Allergy alert: ${allergyWarnings[dishId].join(', ')}`;
        card.querySelector('.food-card-body')?.insertBefore(warning, card.querySelector('.food-card-meta'));
      });
    }
    // The dish slider on the Menu page (js/menu-film.js) shows the same dishes.
    document.dispatchEvent(new CustomEvent('menu:ready', {
      detail: { items, locked: currentMenuLocked, allergyWarnings, favourites: favoriteNames }
    }));
  } catch (error) {
    document.dispatchEvent(new CustomEvent('menu:ready', { detail: { items: [] } }));
    const message = window.ui.sanitizeUserError(error, 'The menu is temporarily unavailable.');
    menuGrid.innerHTML = `<div class="empty-state"><h3>Unable to load today\'s menu</h3><p>${escapeHtml(message)}</p></div>`;
  }
}

function setupCartIndicator() {
  const publicHeader = document.querySelector('.public-header .container');
  if (!publicHeader) return;

  if (document.querySelector('.cart-indicator')) return;

  const cartLink = document.createElement('a');
  cartLink.href = '#';
  cartLink.className = 'cart-indicator';
  cartLink.innerHTML = `
    <span class="cart-count badge rounded-pill bg-danger" style="display:none;">0</span>
    <span>Cart</span>
  `;
  cartLink.addEventListener('click', (event) => {
    event.preventDefault();
    if (cart.length === 0) {
      if (window.ui) window.ui.showToast('Your cart is empty.', 'info');
      return;
    }
    showCartModal();
  });

  const nav = document.querySelector('.public-nav');
  if (nav) {
    nav.appendChild(cartLink);
    try {
      const profile = JSON.parse(localStorage.getItem('ck_user') || '{}');
      if (profile.role === 'customer') {
        const ordersLink = document.createElement('a');
        ordersLink.href = '/pages/my-orders.html';
        ordersLink.className = 'cart-indicator';
        ordersLink.textContent = 'My Orders';
        nav.appendChild(ordersLink);
      }
    } catch (error) {
      // Keep public navigation usable if no customer profile is stored.
    }
  }
  updateCartCount();
}

function showCartModal() {
  if (window.annCart) {
    window.annCart.openDrawer();
    return;
  }
  if (!cart.length) {
    if (window.ui) window.ui.showToast('Your cart is empty.', 'info');
    return;
  }

  const modal = document.createElement('div');
  modal.className = 'modal fade';
  modal.tabIndex = -1;
  modal.innerHTML = `
    <div class="modal-dialog modal-dialog-centered">
      <div class="modal-content">
        <div class="modal-header">
          <h5 class="modal-title">Your cart</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body">
          <div class="list-group" data-cart-items></div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Continue</button>
          <button type="button" class="btn btn-primary" id="checkoutCartButton">Checkout</button>
        </div>
      </div>
    </div>
  `;

  document.body.appendChild(modal);
  const bootstrapModal = new bootstrap.Modal(modal);
  bootstrapModal.show();

  const cartItems = modal.querySelector('[data-cart-items]');
  const checkoutButton = modal.querySelector('#checkoutCartButton');
  const renderCartItems = () => {
    if (!cart.length) {
      cartItems.innerHTML = '<div class="list-group-item text-muted">Your cart is empty. Continue shopping to add dishes.</div>';
      checkoutButton.disabled = true;
      return;
    }

    cartItems.innerHTML = cart.map((item) => `
      <div class="list-group-item d-flex justify-content-between align-items-center gap-3">
        <div class="flex-grow-1">
          <strong>${escapeHtml(item.dishName)}</strong>
          <div class="text-muted">Quantity: ${Number(item.quantity) || 0}</div>
        </div>
        <div class="d-flex align-items-center gap-2">
          <button type="button" class="btn btn-outline-secondary btn-sm" data-cart-action="decrease" data-dish-id="${Number(item.dishId)}" aria-label="Decrease ${escapeHtml(item.dishName)} quantity">&minus;</button>
          <span class="badge bg-secondary">${Number(item.quantity) || 0}</span>
          <button type="button" class="btn btn-outline-secondary btn-sm" data-cart-action="increase" data-dish-id="${Number(item.dishId)}" aria-label="Increase ${escapeHtml(item.dishName)} quantity">+</button>
          <button type="button" class="btn btn-outline-danger btn-sm" data-cart-action="remove" data-dish-id="${Number(item.dishId)}">Remove</button>
        </div>
      </div>
    `).join('');
    checkoutButton.disabled = false;
  };

  renderCartItems();
  cartItems.addEventListener('click', (event) => {
    const button = event.target.closest('[data-cart-action]');
    if (!button) return;

    const dishId = Number(button.dataset.dishId);
    const itemIndex = cart.findIndex((item) => Number(item.dishId) === dishId);
    if (itemIndex === -1) return;

    if (button.dataset.cartAction === 'remove') {
      cart.splice(itemIndex, 1);
    } else if (button.dataset.cartAction === 'increase') {
      cart[itemIndex].quantity = Number(cart[itemIndex].quantity) + 1;
    } else if (button.dataset.cartAction === 'decrease') {
      cart[itemIndex].quantity = Number(cart[itemIndex].quantity) - 1;
      if (cart[itemIndex].quantity <= 0) cart.splice(itemIndex, 1);
    }

    saveCart();
    renderCartItems();
  });

  checkoutButton.addEventListener('click', () => {
    if (!cart.length) return;
    bootstrapModal.hide();
    window.location.href = '/checkout.html';
  });

  modal.addEventListener('hidden.bs.modal', () => {
    bootstrapModal.dispose();
    modal.remove();
  }, { once: true });
}

document.addEventListener('DOMContentLoaded', async () => {
  await initializeMenu();
  setupCartIndicator();
  updateCartCount();
});