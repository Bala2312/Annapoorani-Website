const FALLBACK_DISHES = [
  {
    id: 1,
    name: 'Idli',
    image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/IDLI.jpg',
    description: 'Soft, fluffy rice-lentil cakes served with fresh chutney and sambar.',
    category: 'Breakfast'
  },
  {
    id: 2,
    name: 'Dosa',
    image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/DOSA.webp',
    description: 'Golden, crisp South Indian crepes prepared with traditional batter and care.',
    category: 'Classic'
  },
  {
    id: 3,
    name: 'Pongal',
    image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/PONGAL.jpg',
    description: 'A comforting rice-lentil preparation tempered with pepper, cumin and ghee.',
    category: 'Comfort'
  },
  {
    id: 4,
    name: 'Parotta',
    image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/PAROTTA.jpg',
    description: 'Layered, rich and satisfying — perfectly paired with house-made curries.',
    category: 'Flaky'
  }
];

let cart = JSON.parse(localStorage.getItem('annapooraniCart') || '[]');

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

function addToCart(dishId, dishName, quantity = 1) {
  const existingItem = cart.find(item => Number(item.dishId) === Number(dishId));
  if (existingItem) {
    existingItem.quantity += quantity;
  } else {
    cart.push({ dishId: Number(dishId), dishName, quantity });
  }
  localStorage.setItem('annapooraniCart', JSON.stringify(cart));
  updateCartCount();
  if (window.ui && window.ui.showToast) {
    window.ui.showToast(`${dishName} added to cart`, 'success');
  }
}

function renderMenuGrid(items = []) {
  const menuGrid = document.querySelector('#menuGrid');
  if (!menuGrid) return;

  const fallback = items.length ? items : FALLBACK_DISHES;

  menuGrid.innerHTML = fallback.map((dish) => {
    const dishName = dish.dish_name || dish.name || 'Dish';
    const dishId = dish.dish_id || dish.id || 0;
    const image = dish.image || FALLBACK_DISHES.find((item) => normalizeDishName(item.name) === normalizeDishName(dishName))?.image || '/logo.jpg';
    const description = dish.description || 'Freshly prepared vegetarian comfort food from the Sri Annapoorani kitchen.';
    const category = dish.category || (dishName === 'Idli' ? 'Breakfast' : 'Chef favorite');

    return `
      <article class="food-card">
        <img src="${image}" alt="${dishName}" />
        <div class="food-card-body">
          <div class="category-pill">${category}</div>
          <h3 class="food-card-title">${dishName}</h3>
          <p class="food-card-copy">${description}</p>
          <div class="food-card-meta">
            <button class="btn btn-primary" data-dish-id="${dishId}" data-dish-name="${dishName}">Add to Order</button>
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
    const items = (menuData.menu || []).map((item) => ({
      dish_id: item.dish_id,
      dish_name: item.dish_name,
      id: item.dish_id,
      image: FALLBACK_DISHES.find((fallbackDish) => normalizeDishName(fallbackDish.name) === normalizeDishName(item.dish_name))?.image,
      description: 'Freshly prepared vegetarian comfort food from the Sri Annapoorani kitchen.',
      category: 'Chef favorite'
    }));

    const curatedItems = items.filter((item) => FALLBACK_DISHES.some((fallbackDish) => normalizeDishName(fallbackDish.name) === normalizeDishName(item.dish_name)));
    renderMenuGrid(curatedItems.length ? curatedItems : FALLBACK_DISHES);
  } catch (error) {
    console.warn('Menu fetch failed; using premium local fallback items.', error);
    renderMenuGrid(FALLBACK_DISHES);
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
  }
  updateCartCount();
}

function showCartModal() {
  const items = JSON.parse(localStorage.getItem('annapooraniCart') || '[]');
  if (!items.length) {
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
          <div class="list-group">
            ${items.map((item) => `
              <div class="list-group-item d-flex justify-content-between align-items-center">
                <div>
                  <strong>${item.dishName}</strong>
                  <div class="text-muted">Qty: ${item.quantity}</div>
                </div>
                <span class="badge bg-secondary">${item.quantity}</span>
              </div>
            `).join('')}
          </div>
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

  const checkoutButton = modal.querySelector('#checkoutCartButton');
  checkoutButton.addEventListener('click', () => {
    bootstrapModal.hide();
    window.location.href = '/checkout.html';
  });
}

document.addEventListener('DOMContentLoaded', async () => {
  await initializeMenu();
  setupCartIndicator();
  updateCartCount();
});