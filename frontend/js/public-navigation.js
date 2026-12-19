function publicNavigationEscape(value = '') {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  })[character]);
}

function setupPublicNavToggle(nav) {
  const header = nav.closest('.public-header');
  if (!header || header.querySelector('.public-nav-toggle')) return;
  if (!nav.id) nav.id = 'publicNav';
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'public-nav-toggle';
  toggle.setAttribute('aria-label', 'Open menu');
  toggle.setAttribute('aria-controls', nav.id);
  toggle.setAttribute('aria-expanded', 'false');
  toggle.innerHTML = '<span aria-hidden="true"></span>';
  nav.parentElement.insertBefore(toggle, nav);
  header.classList.add('js-nav');

  const setOpen = (open) => {
    nav.classList.toggle('open', open);
    toggle.setAttribute('aria-expanded', String(open));
    toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
  };
  toggle.addEventListener('click', () => setOpen(!nav.classList.contains('open')));
  nav.addEventListener('click', (event) => {
    if (event.target.closest('a')) setOpen(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && nav.classList.contains('open')) {
      setOpen(false);
      toggle.focus();
    }
  });
  document.addEventListener('click', (event) => {
    if (nav.classList.contains('open') && !header.contains(event.target)) setOpen(false);
  });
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

// Customers always meet the sign-up page first: the home page and checkout send
// anyone who is not signed in to /signup.html (and back here afterwards).
(function gateCustomerPages() {
  const path = window.location.pathname.replace(/\/index(\.html)?$/, '/').replace(/\.html$/, '');
  if (!['/', '/checkout'].includes(path)) return;
  let user = null;
  try { user = JSON.parse(localStorage.getItem('ck_user') || 'null'); } catch (error) { user = null; }
  if (!user || !user.role) {
    const next = path === '/' ? '' : `?next=${encodeURIComponent('/checkout.html')}`;
    window.location.replace(`/signup.html${next}`);
  }
})();

document.addEventListener('DOMContentLoaded', () => {
  const nav = document.querySelector('.public-nav');
  if (!nav) return;

  if (!nav.querySelector('a[href="/policies.html"]')) {
    const policies = document.createElement('a');
    policies.href = '/policies.html';
    policies.textContent = 'Policies';
    // Keep a consistent order: Policies sits before Login when Login exists.
    nav.insertBefore(policies, nav.querySelector('a[href="/pages/login.html"]'));
  }

  setupPublicNavToggle(nav);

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

  if (!nav.querySelector('a[href="/pages/login.html"]') && !profile.role) {
    const login = document.createElement('a');
    login.href = '/signup.html';
    login.textContent = 'Sign up / Log in';
    nav.appendChild(login);
  }
  nav.querySelectorAll('a[href="/pages/login.html"]').forEach((link) => {
    if (profile.role && profile.role !== 'customer') {
      link.href = '/pages/dashboard.html';
      link.textContent = 'Kitchen';
    } else if (profile.role === 'customer') {
      link.remove();
    } else {
      link.href = '/signup.html';
      link.textContent = 'Sign up / Log in';
    }
  });
  if (profile.role === 'customer' && !nav.querySelector('[data-logout]')) {
    const logout = document.createElement('a');
    logout.href = '#';
    logout.dataset.logout = 'true';
    logout.textContent = 'Log out';
    logout.addEventListener('click', (event) => {
      event.preventDefault();
      window.api.logoutCurrentUser();
    });
    nav.appendChild(logout);
  }

  let cart = nav.querySelector('.cart-indicator');
  if (!cart) {
    cart = document.createElement('a');
    cart.href = '#';
    cart.className = 'cart-indicator';
    cart.setAttribute('aria-label', 'View cart');
    cart.innerHTML = '<span>Cart</span><span class="cart-count badge rounded-pill" style="display:none;">0</span>';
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

  const path = window.api && window.api.currentPagePath ? window.api.currentPagePath() : window.location.pathname;
  nav.querySelectorAll('a').forEach((link) => {
    const href = link.getAttribute('href');
    const isCurrent = href === path || (path === '/index.html' && href === '/');
    link.classList.toggle('active', isCurrent);
    if (isCurrent) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
});
