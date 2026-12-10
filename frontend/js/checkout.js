const CHECKOUT_DISHES = [
  { name: 'Idli', image: '/assets/images/dishes/IDLI.jpg' },
  { name: 'Dosa', image: '/assets/images/dishes/DOSA.webp' },
  { name: 'Pongal', image: '/assets/images/dishes/PONGAL.jpg' },
  { name: 'Parotta', image: '/assets/images/dishes/PAROTTA.jpg' },
];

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

function renderCheckoutItems(items) {
  const checkoutItems = document.querySelector('#checkoutItems');
  const summaryCount = document.querySelector('#summaryCount');
  const totalQuantity = items.reduce((sum, item) => sum + Number(item.quantity), 0);

  summaryCount.textContent = `${totalQuantity} ${totalQuantity === 1 ? 'item' : 'items'}`;
  if (!items.length) {
    checkoutItems.innerHTML = '<div class="empty-state"><h5>Your cart is empty</h5><p>Add a dish from the menu to continue.</p><a class="btn btn-primary" href="/menu.html">Browse menu</a></div>';
    return;
  }

  checkoutItems.innerHTML = items.map((item) => {
    const dishName = item.dishName || 'Dish';
    const image = CHECKOUT_DISHES.find((dish) => dish.name.toLowerCase() === dishName.toLowerCase())?.image || '/logo.jpg';
    return `<article class="checkout-item">
      <img src="${image}" alt="${escapeHtml(dishName)}" />
      <div class="checkout-item-copy"><strong>${escapeHtml(dishName)}</strong><span>Quantity ${Number(item.quantity)}</span></div>
      <span class="checkout-item-quantity">×${Number(item.quantity)}</span>
    </article>`;
  }).join('');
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
  const notesInput = document.querySelector('#checkoutNotes');
  const honeypotInput = document.querySelector('#checkoutWebsite');
  const submitButton = document.querySelector('#placeOrderButton');
  const cart = getCheckoutCart();
  let publicOrderingEnabled = false;

  renderCheckoutItems(cart);
  submitButton.disabled = true;

  try {
    const settings = await window.api.apiRequest('/settings/public');
    publicOrderingEnabled = settings.public_ordering_enabled === true;
    submitButton.disabled = !cart.length || !publicOrderingEnabled;
    if (!publicOrderingEnabled) {
      showCheckoutNotice('Online order submission is currently disabled until the business configures pricing and its order-confirmation process.');
    }
  } catch (error) {
    console.error('Unable to load public ordering configuration', error);
    showCheckoutNotice(window.ui.sanitizeUserError(error, 'Ordering configuration is unavailable. Orders cannot be submitted.'));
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
    submitButton.disabled = true;
    submitButton.textContent = 'Sending order…';

    try {
      const menuData = await window.api.apiRequest('/menu/today');
      const menuItems = menuData.menu || [];
      const activeMenu = menuItems.find((item) => item.status === 'published');
      if (!activeMenu) {
        throw new Error('Orders are currently closed. Please check back when the kitchen opens a service.');
      }

      const availableDishIds = new Set(menuItems.map((item) => Number(item.dish_id)));
      const unavailableItem = cart.find((item) => !availableDishIds.has(Number(item.dishId)));
      if (unavailableItem) {
        throw new Error(`${unavailableItem.dishName} is no longer on today's menu. Please update your cart.`);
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
          website_url: honeypotInput.value,
          notes: noteParts.join(' | '),
          items: cart.map((item) => ({ dish_id: Number(item.dishId), quantity: Number(item.quantity), notes: '' })),
        }),
      });

      localStorage.removeItem('annapooraniCart');
      localStorage.removeItem('annapooraniCheckoutDetails');
      document.querySelector('#orderSuccessMessage').textContent = `Order request #${result.order_id} has been received. It is not confirmed or charged by this website.`;
      form.classList.add('d-none');
      document.querySelector('.order-summary').classList.add('d-none');
      document.querySelector('.checkout-heading').classList.add('d-none');
      document.querySelector('#orderSuccess').classList.remove('d-none');
    } catch (error) {
      showCheckoutNotice(window.ui.sanitizeUserError(error, 'Unable to place the order. Please try again.'));
      submitButton.disabled = false;
      submitButton.textContent = 'Check order availability';
    }
  });

  try {
    const savedDetails = JSON.parse(localStorage.getItem('annapooraniCheckoutDetails') || 'null');
    if (savedDetails) {
      nameInput.value = savedDetails.customerName || nameInput.value;
      phoneInput.value = savedDetails.phone || '';
      notesInput.value = savedDetails.notes || '';
      localStorage.removeItem('annapooraniCheckoutDetails');
    }
  } catch (error) {
    localStorage.removeItem('annapooraniCheckoutDetails');
  }
});