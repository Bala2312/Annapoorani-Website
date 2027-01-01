// Customer experience: fixed food-photo background, glass header on scroll,
// reveal-on-scroll, and on the menu page the dish a customer picks becomes the
// background (using the photo the kitchen uploaded for that dish).
(function () {
  const DEFAULT_PHOTO = '/assets/images/hero-leaf.jpg';
  const PLACEHOLDER_PHOTOS = ['/logo.jpg'];
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function buildStage() {
    const stage = document.createElement('div');
    stage.className = 'cx-stage';
    stage.setAttribute('aria-hidden', 'true');
    stage.innerHTML = '<div class="cx-photo"><img alt="" /><img alt="" /></div>';
    const vignette = document.createElement('div');
    vignette.className = 'cx-vignette';
    vignette.setAttribute('aria-hidden', 'true');
    document.body.prepend(vignette);
    document.body.prepend(stage);
    return stage;
  }

  function createPhotoSwitcher(stage) {
    const layers = Array.from(stage.querySelectorAll('img'));
    let active = 0;
    let current = '';
    return function show(src) {
      if (!src || src === current) return;
      current = src;
      const nextIndex = 1 - active;
      const next = layers[nextIndex];
      let done = false;
      const reveal = () => {
        // Fires once per switch, and only if this photo is still the one wanted.
        if (done || current !== src) return;
        done = true;
        next.classList.add('is-on');
        // A soft, blurred copy fills the space around the full photo.
        stage.style.setProperty('--cx-ambient', 'url("' + encodeURI(src).replace(/"/g, '%22') + '")');
        layers[1 - nextIndex].classList.remove('is-on');
        active = nextIndex;
      };
      next.onload = reveal;
      next.onerror = () => {
        if (current === src && src !== DEFAULT_PHOTO) { current = ''; show(DEFAULT_PHOTO); }
      };
      next.src = src;
      if (next.complete && next.naturalWidth) reveal();
    };
  }

  function setupHeader() {
    const header = document.querySelector('.public-header');
    if (!header) return;
    const update = () => header.classList.toggle('is-scrolled', window.scrollY > 24);
    update();
    window.addEventListener('scroll', update, { passive: true });
  }

  function setupParallax(stage) {
    if (reduceMotion || !window.matchMedia('(pointer: fine)').matches) return;
    const photo = stage.querySelector('.cx-photo');
    let frame = 0;
    window.addEventListener('pointermove', (event) => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        const x = event.clientX / window.innerWidth - 0.5;
        const y = event.clientY / window.innerHeight - 0.5;
        const lift = Math.min(window.scrollY / window.innerHeight, 1) * 30;
        photo.style.transform = `translate3d(${-x * 18}px, ${-y * 12 - lift}px, 0) scale(1.06)`;
      });
    }, { passive: true });
  }

  function setupReveal(root = document) {
    if (reduceMotion || !('IntersectionObserver' in window)) return;
    const observer = setupReveal.observer || (setupReveal.observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in');
          setupReveal.observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 }));
    root.querySelectorAll('[data-reveal], .info-card, .story-card, .callout-panel, .contact-panel, .section-shell .section-heading').forEach((el) => {
      if (el.classList.contains('cx-reveal')) return;
      const rect = el.getBoundingClientRect();
      if (rect.top < window.innerHeight) return; // already on screen: no flash
      el.classList.add('cx-reveal');
      observer.observe(el);
    });
  }

  function setupHomeChips() {
    const actions = document.querySelector('.hero-section .hero-actions');
    if (!actions || document.querySelector('.cx-specialties')) return;
    const dishes = ['Idli', 'Dosa', 'Pongal', 'Parotta'];
    const block = document.createElement('div');
    block.className = 'cx-specialties';
    block.innerHTML = `<span>Our specialties</span><div class="cx-chips">${dishes
      .map((name) => `<a class="cx-chip" href="/menu.html#${encodeURIComponent(name.toLowerCase())}">${name}</a>`)
      .join('')}</div>`;
    actions.insertAdjacentElement('afterend', block);
  }

  function setupMenuSelection(show) {
    const grid = document.querySelector('#menuGrid');
    if (!grid) return;
    const caption = document.createElement('div');
    caption.className = 'cx-caption';
    caption.setAttribute('role', 'status');
    caption.setAttribute('aria-live', 'polite');
    caption.innerHTML = '<small>Now serving</small><strong></strong><span></span>';
    document.body.appendChild(caption);

    const nameOf = (card) => (card.querySelector('.food-card-title')?.textContent || '').trim();
    const photoOf = (card) => {
      const src = card.querySelector('img')?.getAttribute('src') || '';
      return src && !PLACEHOLDER_PHOTOS.includes(src) ? src : DEFAULT_PHOTO;
    };
    const setCaption = (card) => {
      caption.querySelector('strong').textContent = nameOf(card);
      caption.querySelector('span').textContent = (card.querySelector('.food-card-meta strong')?.textContent || '').trim();
      caption.classList.add('is-on');
    };

    // Scroll arrows for the dish row.
    const rail = document.createElement('div');
    rail.className = 'cx-rail-head';
    rail.innerHTML = '<span>Hover or tap a dish</span><div class="cx-rail-nav">'
      + '<button type="button" data-rail="-1" aria-label="Scroll dishes left">&#8592;</button>'
      + '<button type="button" data-rail="1" aria-label="Scroll dishes right">&#8594;</button></div>';
    grid.insertAdjacentElement('beforebegin', rail);
    rail.addEventListener('click', (event) => {
      const button = event.target.closest('[data-rail]');
      if (!button) return;
      const step = Math.max(240, grid.clientWidth * 0.8) * Number(button.dataset.rail);
      grid.scrollBy({ left: step, behavior: reduceMotion ? 'auto' : 'smooth' });
    });
    // A mouse wheel scrolls the row sideways while the pointer is over it.
    grid.addEventListener('wheel', (event) => {
      if (Math.abs(event.deltaY) <= Math.abs(event.deltaX) || grid.scrollWidth <= grid.clientWidth) return;
      const atStart = grid.scrollLeft <= 0 && event.deltaY < 0;
      const atEnd = grid.scrollLeft + grid.clientWidth >= grid.scrollWidth - 1 && event.deltaY > 0;
      if (atStart || atEnd) return;
      event.preventDefault();
      grid.scrollLeft += event.deltaY;
    }, { passive: false });

    // Hovering (or keyboard focus) previews a dish in the background straight away.
    let previewTimer = 0;
    const selectedCard = () => grid.querySelector('.food-card.is-selected');
    const preview = (card) => {
      window.clearTimeout(previewTimer);
      previewTimer = window.setTimeout(() => {
        grid.querySelectorAll('.food-card.is-previewing').forEach((el) => el.classList.remove('is-previewing'));
        card.classList.add('is-previewing');
        show(photoOf(card));
        setCaption(card);
      }, 60);
    };
    const endPreview = () => {
      window.clearTimeout(previewTimer);
      grid.querySelectorAll('.food-card.is-previewing').forEach((el) => el.classList.remove('is-previewing'));
      const chosen = selectedCard();
      if (chosen) {
        show(photoOf(chosen));
        setCaption(chosen);
      } else {
        show(DEFAULT_PHOTO);
        caption.classList.remove('is-on');
      }
    };
    grid.addEventListener('pointerover', (event) => {
      if (event.pointerType !== 'mouse') return;
      const card = event.target.closest('.food-card');
      if (card) preview(card);
    });
    grid.addEventListener('pointerleave', (event) => { if (event.pointerType === 'mouse') endPreview(); });
    grid.addEventListener('focusin', (event) => {
      const card = event.target.closest('.food-card');
      if (card) preview(card);
    });

    function select(card, { scroll = false } = {}) {
      if (!card) return;
      grid.querySelectorAll('.food-card.is-selected').forEach((el) => {
        el.classList.remove('is-selected');
        el.setAttribute('aria-pressed', 'false');
      });
      card.classList.add('is-selected');
      card.setAttribute('aria-pressed', 'true');
      show(photoOf(card));
      setCaption(card);
      window.clearTimeout(select.hideTimer);
      if (window.matchMedia('(max-width: 991.98px)').matches) {
        // On phones the caption would cover the cards; show it briefly.
        select.hideTimer = window.setTimeout(() => caption.classList.remove('is-on'), 3500);
      }
      if (scroll) {
        grid.scrollTo({ left: card.offsetLeft - grid.offsetLeft - 4, behavior: reduceMotion ? 'auto' : 'smooth' });
        grid.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' });
      }
    }

    grid.addEventListener('click', (event) => {
      const card = event.target.closest('.food-card');
      if (card) select(card);
    });
    grid.addEventListener('keydown', (event) => {
      if ((event.key === 'Enter' || event.key === ' ') && event.target.classList.contains('food-card')) {
        event.preventDefault();
        select(event.target);
      }
    });

    // Cards are rendered after the menu loads; make them selectable and honour #dish links.
    let handledHash = false;
    const prepare = () => {
      grid.querySelectorAll('.food-card:not([tabindex])').forEach((card) => {
        card.setAttribute('tabindex', '0');
        card.setAttribute('role', 'button');
        card.setAttribute('aria-pressed', 'false');
        card.setAttribute('aria-label', `${nameOf(card)}: show in the background`);
      });
      const wanted = decodeURIComponent(window.location.hash.slice(1)).toLowerCase();
      if (!handledHash && wanted) {
        const match = Array.from(grid.querySelectorAll('.food-card')).find((card) => nameOf(card).toLowerCase().includes(wanted));
        if (match) {
          handledHash = true;
          select(match, { scroll: true });
        }
      }
    };
    new MutationObserver(prepare).observe(grid, { childList: true });
    prepare();
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        grid.querySelectorAll('.food-card.is-selected').forEach((el) => el.classList.remove('is-selected'));
        caption.classList.remove('is-on');
        show(DEFAULT_PHOTO);
      }
    });
  }

  function init() {
    if (!document.body.classList.contains('cx')) return;
    if (document.body.classList.contains('menu-film')) { setupHeader(); return; } // has its own stage
    const stage = buildStage();
    const show = createPhotoSwitcher(stage);
    show(DEFAULT_PHOTO);
    setupHeader();
    setupParallax(stage);
    setupHomeChips();
    setupMenuSelection(show);
    setupReveal();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
