const CHECKOUT_DISHES = [
  { name: 'Idli', image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/IDLI.jpg' },
  { name: 'Dosa', image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/DOSA.webp' },
  { name: 'Pongal', image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/PONGAL.jpg' },
  { name: 'Parotta', image: '/FRONTEND-REFERENCE-SCREEENSHOTS/FOOD%20IMAGES/PAROTTA.jpg' },
];

function getCheckoutCart() {
  try {
    const cart = JSON.parse(localStorage.getItem('annapooraniCart') || '[]');
    return Array.isArray(cart) ? cart.filter((item) => Number(item.dishId) > 0 && Number(item.quantity) > 0) : [];
  } catch (error) {
    return [];
  }
}

function getCheckoutUser() {
  try {
    return JSON.parse(localStorage.getItem('ck_user') || '{}');
  } catch (error) {
    return {};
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
      <img src="${image}" alt="${dishName}" />
      <div class="checkout-item-copy"><strong>${dishName}</strong><span>Quantity ${Number(item.quantity)}</span></div>
      <span class="checkout-item-quantity">×${Number(item.quantity)}</span>
    </article>`;
  }).join('');
}

function showCheckoutNotice(message) {
  const notice = document.querySelector('#checkoutNotice');
  notice.textContent = message;
  notice.classList.remove('d-none');
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('#year').textContent = new Date().getFullYear();
  const form = document.querySelector('#checkoutForm');
  const nameInput = document.querySelector('#checkoutName');
  const phoneInput = document.querySelector('#checkoutPhone');
  const notesInput = document.querySelector('#checkoutNotes');
  const submitButton = document.querySelector('#placeOrderButton');
  const user = getCheckoutUser();
  const cart = getCheckoutCart();

  nameInput.value = user.name || user.full_name || '';
  renderCheckoutItems(cart);
  submitButton.disabled = !cart.length;

  form.addEventListener('input', () => document.querySelector('#checkoutNotice').classList.add('d-none'));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const customerName = nameInput.value.trim();
    const phone = phoneInput.value.trim();
    const userId = Number(user.id);

    if (!cart.length) {
      showCheckoutNotice('Your cart is empty. Add a dish before placing an order.');
      return;
    }
    if (!customerName || !phone) {
      showCheckoutNotice('Enter your name and mobile number to continue.');
      return;
    }
    if (!window.api.getAuthToken() || !Number.isInteger(userId) || userId < 1) {
      const redirectPath = '/checkout.html';
      window.api.setRedirectAfterLogin(redirectPath);
      localStorage.setItem('annapooraniCheckoutDetails', JSON.stringify({ customerName, phone, notes: notesInput.value.trim() }));
      window.location.href = `/pages/login.html?redirect=${encodeURIComponent(redirectPath)}`;
      return;
    }

    submitButton.disabled = true;
    submitButton.textContent = 'Sending order…';

    try {
      const menuData = await window.api.apiRequest('/menu/today');
      const menuItems = menuData.menu || [];
      const activeMenu = menuItems.find((item) => item.status !== 'locked');
      if (!activeMenu) {
        throw new Error('No active menu is available right now. Please try again later.');
      }

      const availableDishIds = new Set(menuItems.map((item) => Number(item.dish_id)));
      const unavailableItem = cart.find((item) => !availableDishIds.has(Number(item.dishId)));
      if (unavailableItem) {
        throw new Error(`${unavailableItem.dishName} is no longer on today's menu. Please update your cart.`);
      }

      const noteParts = ['Payment: pay at collection', `Mobile: ${phone}`];
      const orderNotes = notesInput.value.trim();
      if (orderNotes) noteParts.push(`Customer note: ${orderNotes}`);

      const result = await window.api.apiRequest('/orders', {
        method: 'POST',
        body: JSON.stringify({
          daily_menu_id: Number(activeMenu.menu_id),
          user_id: userId,
          customer_name: customerName,
          notes: noteParts.join(' | '),
          items: cart.map((item) => ({ dish_id: Number(item.dishId), quantity: Number(item.quantity), notes: '' })),
        }),
      });

      localStorage.removeItem('annapooraniCart');
      localStorage.removeItem('annapooraniCheckoutDetails');
      document.querySelector('#orderSuccessMessage').textContent = `Order #${result.order_id} has been received. The kitchen will confirm the total; payment is due at collection.`;
      form.classList.add('d-none');
      document.querySelector('.order-summary').classList.add('d-none');
      document.querySelector('.checkout-heading').classList.add('d-none');
      document.querySelector('#orderSuccess').classList.remove('d-none');
    } catch (error) {
      showCheckoutNotice(window.ui.sanitizeUserError(error, 'Unable to place the order. Please try again.'));
      submitButton.disabled = false;
      submitButton.textContent = 'Place order · pay at collection';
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