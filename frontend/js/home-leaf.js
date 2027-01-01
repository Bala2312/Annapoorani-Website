// Front page film: scrolling moves the camera from dish to dish and ends on a full
// banana leaf. One eased scroll value drives everything, so scrolling back reverses it.
(function () {
  const story = document.getElementById('leafStory');
  if (!story) return;
  const stage = story.querySelector('.lh-stage');
  const scenes = Array.from(story.querySelectorAll('.lh-scene'));
  const world = story.querySelector('.lh-world');
  const floor = story.querySelector('.lh-floor');
  const foods = Array.from(story.querySelectorAll('[data-food]'));
  const bits = Array.from(story.querySelectorAll('.lh-bits img'));
  const steam = story.querySelector('.lh-steam');
  const ending = story.querySelector('.lh-end');
  const LAST = scenes.length - 1;
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const phoneQuery = window.matchMedia('(max-width: 820px)');

  /* Per scene, in fractions of the photo:
     x, w   centre and width of the dish, used to frame it on phones
     foot   lowest point of the dish
     peak   where the food meets the name; tuck is how much of the letters it may hide
     line   where the bottom of the slogan stands (tall: on phones)
     steam  where steam rises from, and how much
     from / to   camera before and after the scene: move x, move y (% of screen), zoom, roll (degrees) */
  const SHOTS = {
    feast: { x: 0.47, w: 0.8, foot: 0.89, line: 0.47, tall: 0.33, steam: [0.24, 0.5, 0.8], from: [0, 0, 1.1, 0], to: [0, 4, 1.16, 0] },
    idli: { x: 0.5, w: 0.66, foot: 0.93, peak: 0.545, steam: [0.45, 0.55, 1], from: [0, -5, 1.2, 0], to: [0, 3, 1.12, 0] },
    sambar: { x: 0.47, w: 0.5, foot: 0.96, peak: 0.2, steam: [0.47, 0.4, 1], from: [0, 9, 1.24, 3], to: [0, -4, 1.08, -1.5] },
    dosa: { x: 0.45, w: 0.72, foot: 0.88, peak: 0.445, steam: [0.45, 0.5, 0.8], from: [9, 0, 1.2, 0], to: [-7, 0, 1.18, 0] },
    pongal: { x: 0.485, w: 0.44, foot: 0.93, peak: 0.45, steam: [0.48, 0.48, 1], from: [0, 2, 1.34, 0], to: [0, 0, 1.06, 0] },
    vada: { x: 0.455, w: 0.72, foot: 1, peak: 0.05, row: true, tuck: 0.35, steam: [0.47, 0.8, 0], from: [-3, 7, 1.22, -7], to: [2, -5, 1.14, 4] },
    coffee: { x: 0.495, w: 0.36, foot: 0.91, peak: 0.52, steam: [0.5, 0.5, 1.2], from: [0, -10, 1.16, 0], to: [0, 3, 1.22, 0] },
  };

  // Resting places on the last leaf: centre x, centre y, width (leaf pixels), landing order.
  const WIDE = {
    idli: [515, 512, 285, 0], sambar: [785, 150, 190, 1], coconut: [594, 118, 152, 2], tomato: [968, 138, 150, 3],
    dosa: [925, 478, 540, 4], pongal: [455, 212, 300, 5], vada: [1292, 500, 205, 6], coffee: [1210, 190, 220, 7],
  };
  const TALL = {
    idli: [205, 685, 285, 0], sambar: [545, 470, 190, 1], coconut: [372, 262, 152, 2], tomato: [520, 650, 150, 3],
    dosa: [372, 965, 540, 4], pongal: [238, 358, 300, 5], vada: [180, 1265, 205, 6], coffee: [520, 1262, 220, 7],
  };
  // Loose leaves, petals and spices: start x, start y (fractions), nearness, spin, turn.
  const BITS = [
    [0.06, 0.3, 1.5, 14, 20], [0.93, 0.72, 1.1, -9, 0], [0.16, 0.8, 0.8, 22, -40], [0.8, 0.2, 0.7, -26, 60],
    [0.97, 0.38, 1.7, 12, 15], [0.27, 0.15, 0.6, 18, -30], [0.7, 0.9, 0.8, -20, 80], [0.04, 0.62, 0.6, 25, 10],
    [0.36, 0.5, 0.45, 30, 120], [0.62, 0.35, 0.5, -18, 200], [0.88, 0.05, 0.9, 20, -70], [0.12, 0.05, 0.8, -15, 130],
  ];

  const clamp = (v) => Math.min(1, Math.max(0, v));
  const smooth = (v) => { const t = clamp(v); return t * t * (3 - 2 * t); };
  const settle = (v) => 1 - Math.pow(1 - clamp(v), 3);
  const mix = (a, b, t) => a + (b - a) * t;

  let W = 0; let H = 0; let top = 0; let range = 1; let phone = false; let bar = 80; let wordsTop = 0.82;

  // ---------- framing ----------
  function frame(scene) {
    wordsTop = phone ? Math.min(wordsTop, 1 - (scene.querySelector('.lh-cap').offsetHeight - 50) / H) : 0.82;
    const shot = SHOTS[scene.dataset.scene];
    const cam = scene.querySelector('.lh-cam');
    const word = scene.querySelector('.lh-word');
    const caption = scene.querySelector('.lh-cap').offsetHeight;
    let iw; let ix; let iy;
    if (phone) {
      iw = Math.min(Math.max((W * 0.94) / shot.w, H * 0.62), H * 1.25);
      const ih = iw / 1.5;
      ix = Math.min(0, Math.max(W - iw, W / 2 - shot.x * iw));
      iy = Math.min(H - caption + 74 - shot.foot * ih, H - ih * 0.9);
    } else {
      iw = Math.max(W, H * 1.5);
      const ih = iw / 1.5;
      ix = (W - iw) / 2;
      iy = Math.min(0, Math.max(H - ih, H - 96 - shot.foot * ih));
    }
    const ih = iw / 1.5;
    cam.style.cssText = `width:${iw}px;height:${ih}px;left:${ix}px;top:${iy}px`;
    shot.box = [ix, iy, iw, ih];

    const title = word.classList.contains('lh-word-title');
    const zoom = still ? 1 : (shot.from[2] + shot.to[2]) / 2;
    const lift = still ? 0 : ((shot.from[1] + shot.to[1]) / 200) * H;
    // The camera zooms around a point 70% down the photo: screen height to photo height, and back.
    const pivot = iy + 0.7 * ih;
    const toPhoto = (y) => pivot + (y - lift - pivot) / zoom;
    const toScreen = (y) => pivot + (y - pivot) * zoom + lift;
    word.style.fontSize = '100px';
    const widest = (W * (phone || title ? 0.9 : 0.94) * 100) / word.offsetWidth;
    word.style.left = `${W / 2 - ix}px`;
    shot.shrink = 1;

    const dish = scene.querySelector('.lh-dish-cut');
    dish.style.transformOrigin = `${shot.x * iw - dish.offsetLeft}px ${shot.foot * ih - dish.offsetTop}px`;
    if (title) {
      // The slogan stands on both sides of the tall dosa, or above it on a phone.
      let line = phone ? shot.tall : shot.line;
      const block = phone ? 3.3 : 1.72;
      if (!phone) {
        const end = toPhoto(bar + 24 + Math.min(widest * block, (H - bar) * 0.33)) - iy;
        shot.shrink = clamp((shot.foot - end / ih) / (shot.foot - line), 0.62, 1);
        line = shot.foot - (shot.foot - line) * shot.shrink;
        dish.style.transform = `scale(${shot.shrink})`;
      }
      const room = iy + line * ih - toPhoto(bar + 16);
      const size = Math.min(widest, Math.max(room / block, phone ? W * 0.135 : 0));
      word.style.fontSize = `${size}px`;
      word.style.top = `${line * ih - word.offsetHeight + size * 0.04 + Math.max(0, size * block - room)}px`;
      return;
    }

    // A dish name hangs under the header, and only the feet of its letters are behind the food.
    // If the food stands too high for that, the food gets smaller.
    const rows = phone && !shot.row ? 2 : 1;
    const block = rows === 2 ? 1.52 : 0.72; // letter height of the whole name, in font sizes
    const ceiling = bar + 24;
    const tuck = (shot.tuck || 0.2) * 0.72;
    const foot = iy + shot.foot * ih;
    const peak = iy + shot.peak * ih;
    const wanted = Math.min(widest, ((H - bar) * (rows === 2 ? 0.42 : 0.34)) / block);
    const reach = (k) => toScreen(foot - (foot - peak) * k);
    const needed = (foot - toPhoto(ceiling + wanted * (block - tuck))) / (foot - peak);
    shot.shrink = clamp(needed, 0.62, 1);
    const size = Math.min(widest, (reach(shot.shrink) - ceiling) / (block - tuck));
    const middle = reach(shot.shrink) + size * (tuck - block / 2);
    word.style.fontSize = `${size}px`;
    word.style.top = `${toPhoto(middle) - iy - word.offsetHeight / 2}px`;
    dish.style.transform = `scale(${shot.shrink})`;
  }

  function measure() {
    phone = phoneQuery.matches;
    const header = document.querySelector('.public-header');
    bar = header ? header.offsetHeight : 80;
    W = stage.clientWidth;
    H = still ? Math.min(window.innerHeight, 900) : stage.clientHeight;
    top = story.getBoundingClientRect().top + window.scrollY;
    range = Math.max(1, story.offsetHeight - H);
    wordsTop = 0.82;
    scenes.forEach((scene, n) => {
      if (still) scene.style.height = `${H}px`;
      if (n < LAST) frame(scene);
    });
    if (!still) sizeSteam();
  }

  // ---------- last scene: the camera is straight above the leaf ----------
  function serve(t, now) {
    const rest = phone ? TALL : WIDE;
    const long = phone ? [718, 1419] : [1419, 718];
    const space = H - bar - ending.offsetHeight + 50;
    const fit = Math.min((W * 0.94) / long[0], (space - 30) / long[1]);
    const zoom = fit * mix(1.5, 1, settle(t / 0.9));
    const turn = mix(-9, 0, settle(t / 0.9));
    world.style.transform = `translate(${W / 2}px, ${bar + space / 2}px) rotate(${turn}deg) scale(${zoom}) translate(${-long[0] / 2}px, ${-long[1] / 2}px)`;
    floor.style.transform = `rotate(${turn * 0.6}deg) scale(${mix(1.45, 1.15, settle(t / 0.9))})`;
    foods.forEach((el) => {
      const r = rest[el.dataset.food];
      const landed = settle((t - 0.08 - r[3] * 0.07) / 0.34);
      const img = el.firstElementChild;
      const height = r[2] * (img.getAttribute('height') / img.getAttribute('width'));
      const out = 1 - landed;
      const x = r[0] + (r[0] - long[0] / 2) * out * 1.1;
      const y = r[1] + (r[1] - long[1] / 2) * out * 1.6;
      el.style.width = `${r[2]}px`;
      el.style.opacity = clamp(landed * 5);
      el.style.transform = `translate(${x - r[2] / 2}px, ${y - height / 2}px) rotate(${out * (r[3] % 2 ? 50 : -50)}deg) scale(${1 + out * 1.6})`;
    });
    return now;
  }

  if (still) {
    const lay = () => { measure(); serve(1, 0); };
    lay();
    phoneQuery.addEventListener('change', lay);
    window.addEventListener('resize', lay);
    if (document.fonts) document.fonts.ready.then(lay);
    return;
  }

  // ---------- steam ----------
  const puffs = Array.from({ length: 16 }, (_, i) => ({ life: i / 16, side: Math.random() - 0.5, size: 0.7 + Math.random() * 0.8, seed: Math.random() * 9 }));
  const pen = steam.getContext('2d');
  const puffPicture = document.createElement('canvas');
  (function paintPuff() {
    puffPicture.width = 128; puffPicture.height = 128;
    const c = puffPicture.getContext('2d');
    const g = c.createRadialGradient(64, 64, 0, 64, 64, 64);
    g.addColorStop(0, 'rgba(255,246,230,0.5)'); g.addColorStop(0.5, 'rgba(255,246,230,0.17)'); g.addColorStop(1, 'rgba(255,246,230,0)');
    c.fillStyle = g; c.fillRect(0, 0, 128, 128);
  })();
  function sizeSteam() { steam.width = Math.round(W / 3); steam.height = Math.round(H / 3); }
  function drawSteam(shot, strength, dt, now) {
    pen.clearRect(0, 0, steam.width, steam.height);
    if (!shot || !shot.steam[2] || strength < 0.02) return;
    const [ix, iy, iw, ih] = shot.box;
    const unit = Math.min(iw, W * 1.6) / 3;
    puffs.forEach((q) => {
      q.life += dt / 5200;
      if (q.life > 1) { q.life -= 1; q.side = Math.random() - 0.5; }
      const sway = Math.sin(now / 1300 + q.seed + q.life * 5) * 0.022 * (0.4 + q.life);
      const x = (ix + (shot.x + (shot.steam[0] - shot.x) * shot.shrink) * iw) / 3 + (q.side * 0.16 + sway) * unit;
      const y = (iy + (shot.foot + (shot.steam[1] - shot.foot) * shot.shrink) * ih) / 3 - q.life * 0.3 * unit;
      const wide = unit * (0.05 + q.life * 0.13) * q.size;
      pen.globalAlpha = Math.sin(Math.PI * q.life) * 0.5 * strength * shot.steam[2];
      pen.drawImage(puffPicture, x - wide / 2, y - wide, wide, wide * 2);
    });
  }

  // ---------- the film ----------
  story.classList.add('is-live');
  let eased = null; let previous = 0; let ticking = 0; let arrival = 0; let onScreen = true;
  let aimX = 0; let aimY = 0; let lookX = 0; let lookY = 0;

  bits.forEach((el, i) => {
    const near = BITS[i][2];
    el.style.width = `${el.getAttribute('src').includes('leaf') ? 62 : 54}px`;
    el.style.filter = near > 1.3 ? 'blur(3px)' : near < 0.55 ? 'blur(1px)' : '';
  });

  function draw(progress, dt, now) {
    const p = progress * LAST;
    scenes.forEach((scene, n) => {
      const t = p - n; // -1 before, 0 on screen, 1 after
      const shown = n === 0 ? 1 : smooth((t + 0.58) / 0.16);
      const covered = n < LAST && t > 0.64;
      const visible = shown > 0.004 && !covered;
      scene.style.visibility = visible ? 'visible' : 'hidden';
      if (!visible) return;
      scene.style.opacity = shown.toFixed(3);
      scene.style.zIndex = n + 1;
      if (n === LAST) { serve(clamp((t + 0.62) / 0.62), now); ending.style.opacity = smooth((t + 0.3) / 0.25); return; }

      const shot = SHOTS[scene.dataset.scene];
      const along = clamp((t + 0.64) / 1.28);
      const intro = n === 0 ? 1 - settle(arrival) : 0;
      // A slow move while the dish is on screen, and a push through it at the cut.
      const push = smooth((t - 0.3) / 0.36) * 0.28;
      const zoom = mix(shot.from[2], shot.to[2], along) + push + intro * 0.16;
      const x = (mix(shot.from[0], shot.to[0], along) * W) / 100;
      const y = (mix(shot.from[1], shot.to[1], along) * H) / 100;
      const roll = mix(shot.from[3], shot.to[3], along);
      const cam = scene.querySelector('.lh-cam');
      const [back, word, dish] = cam.children;
      cam.style.transform = `translate(${x}px, ${y}px) rotate(${roll}deg) scale(${zoom})`;
      back.style.transform = `translate(${lookX * 5}px, ${lookY * 4}px)`;
      word.style.transform = `translate(${lookX * 11 - x * 0.35}px, ${lookY * 8}px) rotate(${-roll}deg) scale(${1 / mix(1, zoom, 0.9)})`;
      dish.style.transform = `translate(${-lookX * 9}px, ${-lookY * 6}px) scale(${shot.shrink * (0.99 + along * 0.02 + push * 0.5)})`;
      // The name rises from behind the dish.
      Array.from(word.children).forEach((part, i) => {
        const up = n === 0 ? settle(arrival * 1.3 - i * 0.2) : settle((t + 0.5 - i * 0.06) / 0.34);
        part.style.transform = `translateY(${(1 - up) * 60}%)`;
        part.style.opacity = clamp(up * 2);
      });
      const caption = scene.querySelector('.lh-cap');
      const read = Math.min(n === 0 ? 1 : smooth((t + 0.34) / 0.2), 1 - smooth((t - 0.3) / 0.16));
      caption.style.opacity = read.toFixed(3);
      caption.style.visibility = read < 0.01 ? 'hidden' : '';
    });

    const now0 = Math.min(LAST - 1, Math.round(p));
    drawSteam(SHOTS[scenes[now0].dataset.scene], 1 - smooth((Math.abs(p - now0) - 0.22) / 0.2), dt, now);

    const size = phone ? 0.62 : 1;
    const reading = now0 === LAST - 1 && p > LAST - 0.6 ? 0 : 1 - smooth((Math.abs(p - now0) - 0.24) / 0.2);
    const nameEnd = phone ? 0.5 : 0.42;
    bits.forEach((el, i) => {
      const [sx, sy, near, spin, turn] = BITS[i];
      const drift = now / 1000;
      const travel = sy - p * 0.52 * near - drift * 0.008 * near;
      const yy = (((travel % 1.4) + 1.4) % 1.4) - 0.2;
      const xx = sx + Math.sin(drift * 0.35 + i * 1.7) * 0.012 * near;
      const angle = turn + p * spin * 7 + Math.sin(drift * 0.5 + i) * spin;
      el.style.transform = `translate(${xx * W - 30 - lookX * 26 * near}px, ${yy * H - lookY * 18 * near}px) rotate(${angle}deg) rotateY(${Math.sin(drift * 0.6 + p * 1.6 + i) * 48}deg) scale(${near * size})`;
      // never over the words at the bottom, nor over the big name while it can be read
      const overName = reading * smooth((0.44 - Math.abs(xx - 0.5)) / 0.08) * smooth((nameEnd - yy) / 0.06);
      el.style.opacity = clamp((wordsTop - 0.06 - yy) / 0.08) * (1 - overName);
    });
  }

  function tick(now) {
    ticking = 0;
    const dt = Math.min(64, now - (previous || now - 16));
    previous = now;
    const goal = clamp((window.scrollY - top) / range);
    if (eased === null) eased = goal;
    eased += (goal - eased) * (1 - Math.exp(-dt / 130));
    lookX += (aimX - lookX) * (1 - Math.exp(-dt / 260));
    lookY += (aimY - lookY) * (1 - Math.exp(-dt / 260));
    arrival = Math.min(1, arrival + dt / 1500);
    draw(eased, dt, now);
    request();
  }
  // Runs only while the film is on screen and the tab is open.
  function request() {
    if (!ticking && onScreen && !document.hidden) ticking = window.requestAnimationFrame(tick);
  }
  new IntersectionObserver((entries) => {
    onScreen = entries[0].isIntersecting;
    if (!onScreen) previous = 0;
    request();
  }).observe(stage);
  document.addEventListener('visibilitychange', () => { previous = 0; request(); });
  window.addEventListener('pointermove', (event) => {
    if (event.pointerType !== 'mouse') return;
    aimX = event.clientX / window.innerWidth - 0.5;
    aimY = event.clientY / window.innerHeight - 0.5;
  }, { passive: true });

  // Load the next photos before they are needed.
  const warm = () => story.querySelectorAll('img[loading="lazy"]').forEach((img) => { img.loading = 'eager'; });
  if (document.readyState === 'complete') warm(); else window.addEventListener('load', warm);

  // Keyboard users: a focused button must be on screen.
  scenes.forEach((scene, n) => scene.addEventListener('focusin', () => {
    if (Math.abs(clamp((window.scrollY - top) / range) * LAST - n) > 0.3) window.scrollTo(0, top + (n / LAST) * range);
  }));

  measure();
  if (window.scrollY > 10) arrival = 1;
  request();
  window.addEventListener('resize', measure);
  if (document.fonts) document.fonts.ready.then(measure);
  if ('ResizeObserver' in window) {
    const watcher = new ResizeObserver(measure);
    [document.querySelector('.public-header'), scenes[0].querySelector('.lh-cap')].forEach((el) => { if (el) watcher.observe(el); });
  }
})();
