// Front page scene: scrolling serves a South Indian meal on a banana leaf.
// One eased scroll value drives everything, so scrolling back up reverses it.
(function () {
  const story = document.getElementById('leafStory');
  if (!story) return;
  const world = story.querySelector('.lh-world');
  const captions = Array.from(story.querySelectorAll('[data-step]'));
  const foods = Array.from(story.querySelectorAll('[data-food]'));
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const phoneQuery = window.matchMedia('(max-width: 820px)');
  const STEPS = 6; // 0 hero, 1-5 dishes, 6 full leaf

  // Resting places on the leaf: centre x, centre y, width (leaf pixels), step it lands on, delay, turn.
  const WIDE = {
    leaf: [1419, 718],
    idli: [515, 512, 285, 1, 0, 0],
    sambar: [785, 150, 190, 2, 0, 0],
    coconut: [594, 118, 152, 2, 0.12, 0],
    tomato: [968, 138, 150, 2, 0.24, 0],
    dosa: [925, 478, 540, 3, 0, 0],
    pongal: [455, 212, 300, 4, 0, 0],
    vada: [1292, 500, 205, 4, 0.2, 0],
    coffee: [1210, 190, 220, 5, 0, 0],
  };
  const TALL = {
    leaf: [718, 1419],
    idli: [205, 685, 285, 1, 0, 0],
    sambar: [545, 470, 190, 2, 0, 0],
    coconut: [372, 262, 152, 2, 0.12, 0],
    tomato: [520, 650, 150, 2, 0.24, 0],
    dosa: [372, 965, 540, 3, 0, 0],
    pongal: [238, 358, 300, 4, 0, 0],
    vada: [180, 1265, 205, 4, 0.2, 0],
    coffee: [520, 1262, 220, 5, 0, 0],
  };
  // Where each dish hovers before it lands: screen x, screen y (fractions), size against its resting size, turn.
  const WIDE_FLOAT = {
    idli: [0.56, 1.02, 1.45, -12], sambar: [0.985, 0.62, 1.5, 10], coconut: [0.7, -0.3, 1.5, 0], tomato: [1.15, 0.9, 1.5, 0],
    dosa: [0.84, 0.3, 1.25, -9], pongal: [1.25, 0.1, 1.5, 12], vada: [0.87, 0.93, 1.5, 16], coffee: [1.2, 0.3, 1.6, 0],
  };
  const TALL_FLOAT = {
    idli: [0.1, 0.94, 1.2, -12], sambar: [1.25, 0.5, 1.5, 10], coconut: [-0.3, 0.3, 1.5, 0], tomato: [1.3, 0.8, 1.5, 0],
    dosa: [0.76, 0.76, 1.05, -9], pongal: [-0.6, 0.6, 1.5, 12], vada: [0.86, 0.985, 1.25, 16], coffee: [1.4, 0.7, 1.6, 0],
  };
  // Camera per step: leaf point to centre (x only matters on phones), zoom against the fitted leaf.
  const WIDE_CAM = [[0, 359, 1], [0, 455, 1.25], [0, 300, 1.01], [0, 400, 0.86], [0, 345, 0.76], [0, 340, 0.76], [709, 359, 0.8]];
  const TALL_CAM = [[359, 0, 1], [290, 660, 1.15], [420, 455, 1.05], [359, 900, 1.05], [330, 760, 0.66], [420, 1150, 1.1], [359, 709, 0.52]];

  const clamp = (v) => Math.min(1, Math.max(0, v));
  const smooth = (v) => { const t = clamp(v); return t * t * (3 - 2 * t); };
  const settle = (v) => 1 - Math.pow(1 - clamp(v), 3);
  const mix = (a, b, t) => a + (b - a) * t;

  function place(el, x, y, scale, turn, width) {
    const img = el.firstElementChild;
    const height = width * (img.getAttribute('height') / img.getAttribute('width'));
    el.style.width = `${width}px`;
    el.style.transform = `translate(${x - width / 2}px, ${y - height / 2}px) rotate(${turn}deg) scale(${scale})`;
  }

  function layStill() {
    const rest = phoneQuery.matches ? TALL : WIDE;
    foods.forEach((el) => { const r = rest[el.dataset.food]; place(el, r[0], r[1], 1, r[5], r[2]); });
  }
  if (still) {
    layStill();
    phoneQuery.addEventListener('change', layStill);
    return;
  }

  story.classList.add('is-live');
  let W = 0; let H = 0; let range = 1; let top = 0; let phone = false;
  let eased = null; let previous = 0; let frame = 0; let arrival = 0; let clear = 0; let endClear = 0;

  function measure() {
    phone = phoneQuery.matches;
    const header = document.querySelector('.public-header');
    if (header) story.style.setProperty('--lh-top', `${header.offsetHeight + 14}px`);
    const stage = story.firstElementChild;
    W = stage.clientWidth;
    H = stage.clientHeight;
    top = story.getBoundingClientRect().top + window.scrollY;
    // Where the words end, so the leaf can start after them.
    const hero = captions[0];
    clear = phone ? hero.offsetTop + hero.offsetHeight + 8 : hero.offsetLeft + hero.offsetWidth + 6;
    endClear = captions[captions.length - 1].offsetTop + captions[captions.length - 1].offsetHeight;
    range = Math.max(1, story.offsetHeight - H);
  }

  function draw(progress) {
    const rest = phone ? TALL : WIDE;
    const float = phone ? TALL_FLOAT : WIDE_FLOAT;
    const cams = phone ? TALL_CAM : WIDE_CAM;
    const p = progress * STEPS;
    const step = Math.min(STEPS - 1, Math.floor(p));
    // Hold on each dish, then move on, so the words can be read.
    const move = smooth((p - step - 0.2) / 0.62);
    const from = cams[step]; const to = cams[step + 1];
    const base = phone ? Math.min((W * 1.06) / 718, H / 1000) : Math.min((W * 0.86) / 1419, (H * 1.02) / 718, (W - clear) / (1419 * 0.76));
    // On phones the finished leaf fills the space under the last words.
    const zoomOf = (cam, n) => (phone && n === STEPS ? Math.min((H - endClear - 44) / 1419 / base, 1) : cam[2]);
    const zoom = base * mix(zoomOf(from, step), zoomOf(to, step + 1), move);
    const ending = step === STEPS - 1 ? move : 0;
    const slide = (1 - settle(arrival)) * (phone ? H * 0.5 : W * 0.5);
    let camX; let camY;
    if (phone) {
      const look = (cam, n) => (n === 0 ? clear : (n === STEPS ? (H + endClear) / 2 : H * 0.68) - cam[1] * zoom);
      camX = W * 0.5 - mix(from[0], to[0], move) * zoom;
      camY = mix(look(from, step), look(to, step + 1), move) + slide;
    } else {
      // The leaf starts where the words end, until the last step centres it.
      camX = mix(clear, W * 0.5 - 709 * zoom, ending) + slide;
      camY = H * mix(0.54, 0.47, ending) - mix(from[1], to[1], move) * zoom;
    }
    world.style.transform = `translate(${camX}px, ${camY}px) scale(${zoom})`;

    foods.forEach((el) => {
      const name = el.dataset.food;
      const r = rest[name]; const f = float[name];
      const landed = settle(smooth((p - (r[3] - 1) - 0.14 - r[4]) / 0.58));
      // Hover positions are on the screen; turn them into leaf coordinates.
      // Once scrolling starts they lift out of the picture until it is their turn.
      const away = smooth((p - 0.1) / 0.8) * 1.6;
      const fx = ((f[0] + (f[0] - 0.66) * away) * W - camX) / zoom;
      const fy = ((f[1] + (f[1] - 0.55) * away) * H - camY) / zoom;
      const hoverScale = f[2] * (base / zoom);
      place(el, mix(fx, r[0], landed), mix(fy, r[1], landed), mix(hoverScale, 1, landed), mix(f[3], r[5], landed), r[2]);
      el.style.zIndex = landed >= 1 ? '1' : '2';
    });

    captions.forEach((el) => {
      const n = Number(el.dataset.step);
      const fadeIn = n === 0 ? 1 : smooth((p - n + 0.42) / 0.26);
      const fadeOut = n === STEPS ? 1 : 1 - smooth((p - n - 0.26) / 0.24);
      const show = Math.min(fadeIn, fadeOut);
      el.style.opacity = show.toFixed(3);
      el.style.visibility = show < 0.01 ? 'hidden' : 'visible';
      el.style.transform = `translateY(${((1 - fadeIn) * 36 - (1 - fadeOut) * 36).toFixed(1)}px)`;
    });
  }

  function tick(now) {
    frame = 0;
    const dt = Math.min(64, now - (previous || now - 16));
    previous = now;
    const goal = clamp((window.scrollY - top) / range);
    if (eased === null) eased = goal;
    eased += (goal - eased) * (1 - Math.exp(-dt / 110));
    if (Math.abs(goal - eased) < 0.00005) eased = goal;
    arrival = Math.min(1, arrival + dt / 1100);
    draw(eased);
    if (eased !== goal || arrival < 1) request();
    else previous = 0;
  }
  function request() { if (!frame) frame = window.requestAnimationFrame(tick); }

  // Keyboard users: a focused button must be on screen.
  captions.forEach((el) => el.addEventListener('focusin', () => {
    const wanted = Number(el.dataset.step) / STEPS;
    if (Math.abs(clamp((window.scrollY - top) / range) - wanted) > 0.05) window.scrollTo(0, top + wanted * range);
  }));

  measure();
  if (window.scrollY > 10) arrival = 1;
  draw(clamp((window.scrollY - top) / range));
  request();
  window.addEventListener('scroll', request, { passive: true });
  window.addEventListener('resize', () => { measure(); request(); });
  // The menu folds after this script runs and fonts arrive late: both move the words.
  const remeasure = () => { measure(); request(); };
  if ('ResizeObserver' in window) {
    const watcher = new ResizeObserver(remeasure);
    [document.querySelector('.public-header'), captions[0], captions[STEPS]].forEach((el) => { if (el) watcher.observe(el); });
  }
})();
