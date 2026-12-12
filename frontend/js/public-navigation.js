function publicNavigationEscape(value = '') {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  })[character]);
}

function getPublicCart() {
  try {
    const items = JSON.parse(localStorage.getItem('annapooraniCart') || '[]');
    return Array.isArray(items) ? items : [];
  } catch (error) {
    return [];
  }
}

function updatePublicCartCount() {
  const count = getPublicCart().reduce((sum, item) => sum + Number(item.quantity || 0), 0);
  const badge = document.querySelector('.cart-count');
  if (badge) {
    badge.textContent = String(count);
    badge.style.display = count > 0 ? 'inline-block' : 'none';
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const nav = document.querySelector('.public-nav');
  if (!nav) return;

  if (!nav.querySelector('a[href="/policies.html"]')) {
    const policies = document.createElement('a');
    policies.href = '/policies.html';
    policies.textContent = 'Policies';
    nav.appendChild(policies);
  }

  let profile = {};
  try {
    profile = JSON.parse(localStorage.getItem('ck_user') || '{}');
  } catch (error) {
    profile = {};
  }

  if (profile.role === 'customer' && !nav.querySelector('a[href="/pages/my-orders.html"]')) {
    if (!nav.querySelector('a[href="/pages/profile.html"]')) {
      const profileLink = document.createElement('a');
      profileLink.href = '/pages/profile.html';
      profileLink.textContent = 'Profile';
      nav.appendChild(profileLink);
    }
    const orders = document.createElement('a');
    orders.href = '/pages/my-orders.html';
    orders.textContent = 'My Orders';
    nav.appendChild(orders);
  }

  if (!nav.querySelector('a[href="/pages/login.html"]') && profile.role !== 'customer') {
    const login = document.createElement('a');
    login.href = '/pages/login.html';
    login.textContent = 'Login';
    nav.appendChild(login);
  }

  let cart = nav.querySelector('.cart-indicator');
  if (!cart) {
    cart = document.createElement('a');
    cart.href = '#';
    cart.className = 'cart-indicator';
    cart.innerHTML = '<span class="cart-count badge rounded-pill bg-danger" style="display:none;">0</span><span>Cart</span>';
    nav.appendChild(cart);
  }

  cart.addEventListener('click', (event) => {
    event.preventDefault();
    const items = getPublicCart();
    if (!items.length) {
      if (window.ui) window.ui.showToast('Your cart is empty.', 'info');
      return;
    }
    window.location.href = '/checkout.html';
  });

  updatePublicCartCount();

  const path = window.location.pathname;
  nav.querySelectorAll('a').forEach((link) => {
    const href = link.getAttribute('href');
    if (href === path || (path === '/' && href === '/') || (path === '/menu.html' && href === '/menu.html')) {
      link.classList.add('active');
    }
  });
});
