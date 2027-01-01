// Menu page slider. Every dish on today's menu gets a studio scene: a South Indian
// room, its name in giant letters, the dish in front, steam and floating spices.
// The food is real 3D (js/menu-3d.js); devices that can't draw 3D get the flat version.
// Picking a dish wipes the current scene away while the next one slides in.
(function () {
  const stage = document.getElementById('menuStage');
  if (!stage) return;
  const holder = stage.querySelector('.mf-slides');
  const panel = stage.querySelector('.mf-panel');
  const info = stage.querySelector('.mf-info');
  const buy = stage.querySelector('.mf-buy');
  const list = stage.querySelector('.mf-dishes');
  const light = stage.querySelector('.mf-light');
  const steam = stage.querySelector('.mf-steam');
  const grid = document.getElementById('menuGrid');
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const PICTURES = '/assets/images/scenes/';
  const flat = window.menuServe;
  let serve = flat;
  // 3D needs a graphics chip; without one it would stutter, so the flat version is used.
  const real = new Promise((done) => {
    const save = navigator.connection && navigator.connection.saveData;
    const test = document.createElement('canvas').getContext('webgl2', window.menu3dAlways ? {} : { failIfMajorPerformanceCaveat: true });
    if (!test || save) { done(null); return; }
    const end = test.getExtension('WEBGL_lose_context'); if (end) end.loseContext();
    const script = document.createElement('script'); script.src = '/js/menu-3d.js';
    script.onload = () => window.menu3d.init().then(done, () => done(null)); script.onerror = () => done(null);
    document.head.append(script);
    window.setTimeout(() => done(null), 9000);
  });

  /* Studio dishes. box: the cut-out inside its photo (width of the photo; x is the dish's
     centre). top: where the food meets the name, as a fraction of the cut-out. tuck: how
     much of the letters the food may hide. steam: where it rises (fraction), and how much. */
  // stand: shown as photographed; every other dish falls on a banana leaf (js/menu-serve.js).
  const DISHES = {
    idli: { names: ['idli', 'idly'], tamil: 'இட்லி', x: 0.504, w: 0.6445, ratio: 990 / 403, top: 0.03, steam: [0.42, 0.1, 1] },
    dosa: { names: ['dosa', 'dosai', 'plain dosa'], tamil: 'தோசை', x: 0.545, w: 0.8913, ratio: 1369 / 456, top: 0.02, steam: [0.4, 0.3, 0.9] },
    masala: { names: ['masala dosa'], scene: 'dosa', tamil: 'மசாலா தோசை', x: 0.545, w: 0.8913, ratio: 1369 / 456, top: 0.02, steam: [0.4, 0.3, 0.9], stand: true },
    pongal: { names: ['pongal', 'ven pongal', 'ghee pongal'], tamil: 'பொங்கல்', x: 0.485, w: 0.4108, ratio: 631 / 506, top: 0.03, steam: [0.5, 0.15, 1] },
    parotta: { names: ['parotta', 'porotta', 'barotta'], tamil: 'பரோட்டா', x: 0.5026, w: 0.7565, ratio: 1162 / 502, top: 0.03, steam: [0.78, 0.25, 1] },
    lemon: { names: ['lemon rice'], tamil: 'எலுமிச்சை சாதம்', x: 0.508, w: 0.7702, ratio: 1183 / 552, top: 0.05, steam: [0.48, 0.15, 0.8] },
    vada: { names: ['vada', 'vadai', 'medu vada'], tamil: 'வடை', x: 0.437, w: 0.5345, ratio: 821 / 983, top: 0.04, tuck: 0.35, steam: [0.5, 0.8, 0], stand: true },
    coffee: { names: ['coffee', 'filter coffee', 'south indian hot filter coffee'], tamil: 'காபி', x: 0.495, w: 0.3242, ratio: 498 / 934, top: 0.53, steam: [0.5, 0.52, 1.2], stand: true },
  };
  /* Rooms: colour behind the photo and what floats around. */
  const ROOMS = {
    idli: { room: '#0d2a24', bits: ['leaf1', 'leaf2', 'flower', 'leaf3', 'leaf4'] },
    dosa: { room: '#2c0a08', bits: ['petal', 'chilli', 'leaf2', 'flower', 'leaf1'] },
    pongal: { room: '#8a5518', shade: 0.66, bits: ['cashew', 'leaf1', 'leaf3', 'cashew', 'leaf4'] },
    parotta: { room: '#170a12', bits: ['chilli', 'leaf1', 'leaf4', 'petal', 'chilli'] },
    lemon: { room: '#06383c', bits: ['leaf2', 'chilli', 'cashew', 'leaf1', 'leaf3'] },
    vada: { room: '#131a3c', bits: ['leaf1', 'cashew', 'leaf3', 'chilli', 'leaf2'] },
    coffee: { room: '#17120a', bits: ['flower', 'petal', 'petal', 'flower', 'petal'] },
    hall: { room: '#0c2012', bits: ['petal', 'leaf1', 'flower', 'leaf3', 'petal'] },
  };
  // A room for dishes that only have the kitchen's own photo, from words in the name.
  const ROOM_WORDS = [
    ['coffee', /coffee|tea|milk|drink/], ['dosa', /dosa|roast|uth?app?am/], ['parotta', /parotta|porotta|chapat|poori|kothu/],
    ['lemon', /lemon|rice|sadam|biryani|curd/], ['vada', /vada|bajji|bonda/], ['pongal', /pongal|sweet|laddu|laddoo|kesari/], ['idli', /idli|idly|idiyappam|kichadi|upma/],
  ];
  // Floating pieces: centre x, y and width (share of the screen's smaller side), turn, blurred (close to the camera) or not.
  const PIECES = [
    [0.06, 0.42, 0.1, -20], [0.94, 0.46, 0.11, 30], [0.13, 0.64, 0.11, 12], [0.87, 0.7, 0.08, -35], [0.97, 0.12, 0.08, 70],
    [0.015, 0.8, 0.3, 24, 9], [0.995, 0.74, 0.24, -30, 9],
  ];
  // How much of the old scene is covered over time: slow start, rush, soft landing.
  const COVER = [[0, 0], [0.031, 0.006], [0.134, 0.012], [0.206, 0.023], [0.278, 0.047], [0.34, 0.07], [0.412, 0.105], [0.485, 0.158], [0.546, 0.246], [0.583, 0.55], [0.62, 0.825], [0.69, 0.9], [0.79, 0.94], [0.85, 0.956], [0.93, 0.975], [1, 1]];
  const WIPE = 970;
  const PUSH = { room: 0.06, word: 0.4, dish: 0.15, bits: 0.55, near: 0.75 };

  const clamp = (v, low = 0, high = 1) => Math.min(high, Math.max(low, v));
  const ease = (v) => 1 - (1 - v) * (1 - v);
  const covered = (t) => {
    const n = COVER.findIndex((point) => point[0] >= t);
    if (n <= 0) return t >= 1 ? 1 : 0;
    const [a, b] = [COVER[n - 1], COVER[n]];
    const k = (t - a[0]) / (b[0] - a[0]);
    return a[1] + (b[1] - a[1]) * k * k * (3 - 2 * k);
  };
  const make = (tag, className, parent) => { const el = document.createElement(tag); if (className) el.className = className; if (parent) parent.append(el); return el; };
  const picture = (src, className, parent) => { const el = make('img', className, parent); el.alt = ''; el.draggable = false; el.src = src; return el; };
  const money = (value) => `₹${Number(value).toFixed(2).replace(/\.00$/, '')}`;

  let dishes = []; let now = -1; let locked = false; let warnings = {}; let favourites = [];
  let servedAt = 0; // when the food of the current dish starts to fall
  const crumbs = document.createElement('canvas'); crumbs.className = 'mf-crumbs';
  const crumbPen = crumbs.getContext('2d');
  let W = 0; let H = 0; let bar = 80; let moving = null; let arrivedAt = 0; let waiting = null;
  let aimX = 0; let aimY = 0; let lookX = 0; let lookY = 0;

  // ---------- which picture and room a dish gets ----------
  function plan(item) {
    const name = String(item.dish_name || 'Dish').trim();
    const plain = name.toLowerCase().replace(/[^a-z ]/g, ' ').replace(/\s+/g, ' ').trim();
    const known = Object.keys(DISHES).find((key) => DISHES[key].names.includes(plain));
    const url = item.image_url || '';
    // A photo the kitchen uploaded on the SOP page always wins over ours.
    const uploaded = url && !(/^\/assets\/images\/dishes\/(?!dish-)/.test(url)) && url !== '/logo.jpg';
    const word = (ROOM_WORDS.find(([, words]) => words.test(plain)) || ['hall'])[0];
    const studio = known && !uploaded;
    return {
      item, name, known, studio, id: Number(item.dish_id), price: Number(item.unit_price),
      room: (known && DISHES[known].scene) || known || word, photo: studio ? flat.thumbs[known] || `${PICTURES}${DISHES[known].scene || known}-dish.webp` : url || '/logo.jpg',
      falls: !(studio && DISHES[known].stand),
      shape: studio ? DISHES[known] : { x: 0.5, ratio: 1, top: 0, tuck: 0.14, steam: [0.5, 0.2, 0.7], plate: true },
      steamFrom: studio ? DISHES[known].steam : [0.5, 0.2, 0.7],
    };
  }

  // An uploaded picture with its background removed stands on the table like our own.
  function inspect(dish) {
    const img = dish.el.dish;
    if (dish.studio || !img.naturalWidth) return;
    const scale = Math.min(1, 240 / Math.max(img.naturalWidth, img.naturalHeight));
    const w = Math.max(1, Math.round(img.naturalWidth * scale)); const h = Math.max(1, Math.round(img.naturalHeight * scale));
    const canvas = make('canvas'); canvas.width = w; canvas.height = h;
    const pen = canvas.getContext('2d', { willReadFrequently: true });
    let data;
    try { pen.drawImage(img, 0, 0, w, h); data = pen.getImageData(0, 0, w, h).data; } catch (error) { return; }
    let x0 = w; let x1 = 0; let y0 = h; let y1 = 0; let clear = 0;
    for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) {
      if (data[(y * w + x) * 4 + 3] < 40) { clear += 1; continue; }
      x0 = Math.min(x0, x); x1 = Math.max(x1, x + 1); y0 = Math.min(y0, y); y1 = Math.max(y1, y + 1);
    }
    if (clear < w * h * 0.08 || x1 <= x0 || y1 <= y0) return;
    dish.shape = { x: 0.5, ratio: (x1 - x0) / (y1 - y0), top: 0.03, steam: [0.5, 0.2, 0.8], trim: [x0 / w, y0 / h, (x1 - x0) / w, (y1 - y0) / h] };
  }

  // ---------- building a scene ----------
  function build(dish) {
    if (dish.el) return dish.el;
    const room = ROOMS[dish.room];
    const slide = make('div', 'mf-slide', holder);
    slide.style.setProperty('--room', room.room);
    const camera = make('div', 'mf-camera', slide);
    const layer = (name) => { const el = make('div', 'mf-layer', camera); el.dataset.push = name; return el; };
    const el = { slide, camera, layers: [] };
    el.room = picture(`${PICTURES}${dish.room}-back.webp`, 'mf-room', layer('room'));
    make('div', 'mf-tint', camera.firstChild);
    const bits = layer('bits'); // behind the name, so the name can always be read
    if (room.shade) el.room.style.filter = `brightness(${room.shade})`;
    const word = layer('word');
    el.scrim = make('div', 'mf-scrim', word); // darkens the room behind the name
    el.word = make('h2', 'mf-word', word);
    el.food = layer('dish');
    el.dish = picture(dish.photo, 'mf-dish'); // measured here; shown only when it does not fall
    if (!dish.falls) el.food.append(el.dish);
    const near = layer('near');
    PIECES.forEach((piece, i) => {
      const kind = room.bits[i % 5];
      const bit = make('div', 'mf-bit', piece[4] ? near : bits);
      const img = picture(`${PICTURES}${piece[4] ? 'soft-' : ''}${kind}.webp`, '', bit);
      img.style.setProperty('--turn', `${piece[3]}deg`);
      img.style.setProperty('--time', `${(3.2 + Math.random() * 1.8).toFixed(2)}s`);
      img.style.setProperty('--wait', `${(-4 * Math.random()).toFixed(2)}s`);
    });
    el.bits = Array.from(camera.querySelectorAll('.mf-bit'));
    el.layers = Array.from(camera.children);
    dish.el = el;
    el.ready = (el.dish.decode ? Promise.all([el.dish.decode(), el.room.decode(), ...(dish.studio && dish.falls && !serve.real ? fill(dish).images.map((img) => img.decode()) : [])]) : Promise.resolve()).catch(() => {});
    el.dish.addEventListener('load', () => { inspect(dish); if (dish.falls && !dish.studio && !serve.real) fill(dish); place(dish); });
    el.dish.addEventListener('error', () => { if (!el.dish.src.endsWith('/logo.jpg')) el.dish.src = '/logo.jpg'; });
    if (el.dish.complete) inspect(dish);
    if (dish.falls && !el.serve && !serve.real) fill(dish);
    place(dish);
    return el;
  }

  function fill(dish) {
    const plan = serve.planFor(dish.studio ? dish.known : '', dish.room, dish.shape, dish.el.dish.src, dish.el.dish);
    dish.el.serve = serve.build(dish.el.food, plan);
    return dish.el.serve;
  }

  // Models a dish in 3D. A photo from another website can't be used in 3D and is shown flat.
  function prepare(dish) {
    if (!serve.real || !dish.falls || dish.el.serve) return;
    if (!dish.studio) {
      try { ruler.canvas.width = 1; ruler.drawImage(dish.el.dish, 0, 0, 1, 1); ruler.getImageData(0, 0, 1, 1); } catch (error) { dish.falls = false; }
      ruler.canvas.width = 1;
      if (!dish.falls) { dish.el.dish.classList.toggle('is-plate', Boolean(dish.shape.plate)); dish.el.food.append(dish.el.dish); place(dish); return; }
    }
    fill(dish); place(dish);
  }
  // Brings the food of the current dish on stage; it starts to fall at the given time.
  function bring(dish, at) {
    if (!dish.el.serve) return;
    if (serve.real) { dish.el.food.append(serve.canvas); serve.start(dish.el.serve, at - 250); }
    if (still) { place(dish); return; }
    servedAt = at;
    serve.show(dish.el.serve, -1);
  }
  // Other dishes are modelled one at a time while nothing else is happening.
  function prepareNext() {
    if (!serve.real) return;
    const later = window.requestIdleCallback || ((work) => window.setTimeout(work, 60));
    window.setTimeout(() => later(() => {
      const next = dishes.find((dish) => dish.falls && dish.studio && (!dish.el || !dish.el.serve));
      const busy = moving || (servedAt && performance.now() - servedAt < 4200);
      if (next && !busy) { build(next); prepare(next); }
      if (next) prepareNext();
    }), 350);
  }

  // Splits a long name over two lines when that makes the letters bigger.
  const ruler = document.createElement('canvas').getContext('2d');
  function widthOf(text) { ruler.font = '100px "Rozha One", Georgia, serif'; return ruler.measureText(text.toUpperCase()).width * 0.985; }
  function setName(dish, wide, tall) {
    const words = dish.name.split(/\s+/);
    const options = [[dish.name]];
    for (let i = 1; i < words.length; i += 1) options.push([words.slice(0, i).join(' '), words.slice(i).join(' ')]);
    if (words.length > 3) options.push([words.slice(0, Math.ceil(words.length / 3)).join(' '), words.slice(Math.ceil(words.length / 3), Math.ceil((2 * words.length) / 3)).join(' '), words.slice(Math.ceil((2 * words.length) / 3)).join(' ')]);
    let best = null;
    options.forEach((lines) => {
      const size = Math.min((wide * 100) / Math.max(...lines.map(widthOf)), tall / (lines.length * 0.8 - 0.08));
      if (!best || size > best.size * 1.12) best = { lines, size };
    });
    dish.el.word.replaceChildren(...best.lines.map((line) => { const span = make('span'); span.textContent = line; return span; }));
    return best;
  }

  function place(dish) {
    if (!dish.el || !W) return;
    const { el } = dish;
    const phone = W <= 820;
    const onLeaf = dish.falls && el.serve;
    const lines = onLeaf ? serve.outline(el.serve.plan, phone) : null;
    const shape = onLeaf ? { x: dish.shape.x, ratio: lines.ratio, top: 0, tuck: 0.16 } : dish.shape;
    const iw = Math.max(W, H * 1.5); const ih = iw / 1.5;
    const ix = clamp(W / 2 - shape.x * iw, W - iw, 0);
    const iy = (H - ih) * 0.75;
    Object.assign(el.room.style, { width: `${iw}px`, height: `${ih}px`, left: `${ix}px`, top: `${iy}px` });

    const text = panel.offsetHeight || 200;
    const foot = H - text + (phone ? 64 : onLeaf ? 104 : 78); // the panel fades in above its words
    const space = foot - bar - 24;
    const tuck = (shape.tuck || 0.2) * 0.72;
    const name = setName(dish, W * (phone ? 0.92 : 0.9), space * (phone ? 0.36 : onLeaf ? 0.34 : 0.4));
    let size = name.size;
    const block = (s) => s * (name.lines.length * 0.8 - 0.08);
    // The dish fills what is left under the name, up to the width of the screen.
    const room = space - block(size) + tuck * size;
    const body = 1 - shape.top;
    const wide = onLeaf ? Math.min(W * (phone ? serve.fit(el.serve.plan, 0.86) : 0.94), (room / body) * shape.ratio)
      : Math.min(W * (phone ? 0.96 : 0.84), (room / body) * shape.ratio, iw * (shape.w || 0.5) * 1.12);
    const high = wide / shape.ratio;
    const peak = foot - high * body;
    const spare = Math.max(0, peak + tuck * size - block(size) - bar - 24);
    const lift = phone ? spare * 0.45 : spare * 0.3;
    const left = (onLeaf ? W / 2 : clamp(shape.x * iw + ix, W * 0.42, W * 0.58)) - wide / 2;
    const top = foot - high - lift;
    if (onLeaf) {
      serve.place(el.serve, left, top - lines.top * wide, wide, phone ? 0.86 : 1);
      if (still) { if (!serve.real || dish === dishes[now]) serve.show(el.serve, 1e6); }
      else if (dish !== dishes[now] || !servedAt) serve.show(el.serve, -1);
    } else el.dish.style.cssText = `width:${wide}px;height:${high}px;left:${left}px;top:${top}px`;
    el.word.style.fontSize = `${size}px`;
    // Letters are centred in their lines, so the block ends 0.04 of a line above the box.
    el.word.style.top = `${top + high * shape.top + tuck * size - block(size) - size * 0.04}px`;
    Object.assign(el.scrim.style, { top: `${top + high * shape.top + tuck * size - block(size) - size * 0.55}px`, height: `${block(size) + size * 1.1}px` });
    const main = onLeaf && !serve.real ? el.serve.plan.pieces[el.serve.plan.pieces.length - 1] : null;
    dish.steamAt = onLeaf && serve.real ? [...el.serve.steam, dish.steamFrom[2] * 0.6] : main ? [left + el.serve.at(main.x), top + main.w * wide * 0.25, main.w * wide * 1.3, dish.steamFrom[2]]
      : [left + wide * shape.steam[0], top + high * shape.steam[1], wide, shape.steam[2]];

    const unit = Math.min(W, H);
    el.bits.forEach((bit, i) => {
      const [x, y, w] = PIECES[i];
      const width = w * unit * (phone ? 1.15 : 1) * (PIECES[i][4] ? 1.3 : 1);
      bit.style.width = `${width}px`;
      bit.style.left = `${x * W - width / 2}px`;
      bit.style.top = `${bar + (y + (phone && i > 4 ? 0.2 : 0)) * (foot - bar) - width / 2}px`; // below the food on phones
      bit.style.visibility = phone && i === 4 ? 'hidden' : '';
    });
  }

  function measure() {
    const header = document.querySelector('.public-header');
    bar = header ? header.querySelector('.container').offsetHeight : 80;
    W = stage.clientWidth; H = stage.clientHeight;
    if (serve.real) serve.size(W, H); else { crumbs.width = W; crumbs.height = H; }
    steam.width = Math.round(W / 3); steam.height = Math.round(H / 3);
    dishes.forEach(place);
    underline();
  }

  // ---------- words, price, cart ----------
  function describe(dish) {
    const { item } = dish;
    info.replaceChildren();
    const tamil = dish.known ? DISHES[dish.known].tamil : '';
    if (tamil && dish.name.toLowerCase() !== 'masala dosa') { const el = make('span', 'mf-tamil', info); el.lang = 'ta'; el.textContent = tamil; }
    const text = make('p', '', info);
    text.textContent = item.dish_description || 'Freshly prepared vegetarian comfort food from the Sri Annapoorani kitchen.';
    const notes = make('div', 'mf-notes');
    if (item.menu_label) make('span', '', notes).textContent = item.menu_label;
    if (favourites.includes(dish.name.toLowerCase())) make('span', '', notes).textContent = 'Recommended for you';
    const allergy = warnings[String(dish.id)];
    if (allergy && allergy.length) make('em', 'ao-allergy', notes).textContent = `⚠ Allergy alert: ${allergy.join(', ')}`;
    if (notes.children.length) info.append(notes);
    sell(dish);
  }
  function sell(dish) {
    const priced = Number.isFinite(dish.price) && dish.price > 0;
    const inCart = window.annCart ? window.annCart.qtyOf(dish.id) : 0;
    const focused = buy.contains(document.activeElement) ? document.activeElement.dataset.step : null;
    buy.replaceChildren();
    if (priced) make('span', 'mf-price', buy).textContent = money(dish.price);
    if (inCart > 0 && !locked) {
      const count = make('div', 'mf-count', buy);
      [[-1, '−', `One less ${dish.name}`], null, [1, '+', `One more ${dish.name}`]].forEach((part) => {
        if (!part) { const out = make('output', '', count); out.textContent = inCart; out.setAttribute('aria-label', `${inCart} in your cart`); return; }
        const button = make('button', '', count); button.type = 'button'; button.dataset.step = part[0]; button.textContent = part[1]; button.setAttribute('aria-label', part[2]);
      });
    } else {
      const button = make('button', 'mf-add', buy);
      button.type = 'button'; button.dataset.step = '1';
      button.disabled = locked || !priced;
      button.textContent = locked ? 'Orders closed' : priced ? 'Add to order' : 'Price unavailable';
    }
    if (focused) (buy.querySelector(`[data-step="${focused}"]`) || buy.querySelector('button')).focus();
  }
  buy.addEventListener('click', (event) => {
    const button = event.target.closest('[data-step]');
    const dish = dishes[now];
    if (!button || !dish) return;
    const have = window.annCart ? window.annCart.qtyOf(dish.id) : 0;
    if (!have) addToCart(dish.id, dish.name, 1);
    else window.annCart.setQty(dish.id, have + Number(button.dataset.step));
  });
  window.addEventListener('cart:changed', () => { if (dishes[now]) sell(dishes[now]); });

  function underline() {
    const line = list.querySelector('.mf-line'); const tab = list.children[now];
    if (!line || !tab) return;
    line.style.transform = `translateX(${tab.offsetLeft}px) scaleX(${tab.offsetWidth})`;
    list.scrollTo({ left: tab.offsetLeft - (list.clientWidth - tab.offsetWidth) / 2, behavior: still ? 'auto' : 'smooth' });
  }

  // ---------- changing dish ----------
  function show(next, direction) {
    if (!dishes.length) return;
    const ahead = next > now ? 1 : -1;
    next = (next + dishes.length) % dishes.length;
    if (next === now) { waiting = null; return; }
    if (moving) { waiting = [next, direction]; return; } // the last pick is played next
    const from = dishes[now]; const to = dishes[next];
    const way = direction || ahead;
    if (serve.real && from && from.el.serve && serve.canvas.parentNode === from.el.food) serve.canvas.replaceWith(serve.snapshot());
    build(to);
    now = next; servedAt = 0;
    Array.from(list.querySelectorAll('.mf-pick')).forEach((tab, i) => { if (i === next) tab.setAttribute('aria-current', 'true'); else tab.removeAttribute('aria-current'); });
    describe(to);
    measure();
    window.history.replaceState(null, '', `#${encodeURIComponent(to.name.toLowerCase())}`);
    [next + 1, next - 1].forEach((n) => build(dishes[(n + dishes.length) % dishes.length]));
    if (still) {
      to.el.ready.then(() => { prepare(to); bring(to, 0); if (from) from.el.food.querySelectorAll('canvas.mf-3d').forEach((el) => { if (el !== serve.canvas) el.remove(); }); });
      holder.querySelectorAll('.mf-slide').forEach((el) => el.classList.toggle('is-on', el === to.el.slide));
      return;
    }
    // Wait for the photo, but never for long.
    const old = from ? from.el.slide : holder.querySelector('.mf-loading');
    moving = { from, old, to, way, start: 0 };
    let begun = false;
    const begin = () => {
      if (begun) return;
      begun = true;
      holder.append(old); // the old scene lies on top and is wiped away
      to.el.slide.classList.add('is-on');
      push(to, way, 0);
      moving.start = performance.now();
      bring(to, moving.start + 500); // the empty leaf is on screen by then
      moving.start = performance.now(); // the first picture of a dish takes a moment
      if (servedAt) servedAt = moving.start + 500;
      if (!serve.real) to.el.food.after(crumbs);
      light.classList.remove('is-up'); void light.offsetWidth; light.classList.add('is-up');
      request();
    };
    to.el.ready.then(() => { prepare(to); if (!begun) begin(); else if (dishes[now] === to && !servedAt) bring(to, performance.now() + 200); });
    window.setTimeout(begin, 900);
  }
  function push(dish, way, k) {
    dish.el.layers.forEach((layer) => { layer.style.transform = `translateX(${way * (1 - k) * PUSH[layer.dataset.push] * W}px)`; });
  }
  function wipe(time) {
    const { from, old, to, way, start } = moving;
    if (!start) return;
    const t = (time - start) / WIPE;
    const c = covered(clamp(t));
    old.style.clipPath = way > 0 ? `inset(0 ${c * 100}% 0 0)` : `inset(0 0 0 ${c * 100}%)`;
    if (from) from.el.layers.forEach((layer) => { layer.style.transform = `translateX(${-way * c * 0.14 * W}px)`; });
    const k = ease(clamp((t - 0.5) / 0.52));
    push(to, way, k);
    if (!arrivedAt || arrivedAt < start) arrivedAt = start + WIPE * 0.5;
    if (t < 1 || k < 1) return;
    old.classList.remove('is-on'); old.style.clipPath = '';
    if (from) { push(from, way, 1); from.el.food.querySelectorAll('canvas.mf-3d').forEach((el) => { if (el !== serve.canvas) el.remove(); }); } else old.remove();
    moving = null;
    if (waiting) { const [n, d] = waiting; waiting = null; show(n, d); }
  }

  // ---------- steam, camera ----------
  const puffs = Array.from({ length: 16 }, (_, i) => ({ life: i / 16, side: Math.random() - 0.5, size: 0.7 + Math.random() * 0.8, seed: Math.random() * 9 }));
  const pen = steam.getContext('2d');
  const puff = make('canvas');
  (function paint() {
    puff.width = 128; puff.height = 128;
    const c = puff.getContext('2d'); const g = c.createRadialGradient(64, 64, 0, 64, 64, 64);
    g.addColorStop(0, 'rgba(255,246,230,0.5)'); g.addColorStop(0.5, 'rgba(255,246,230,0.17)'); g.addColorStop(1, 'rgba(255,246,230,0)');
    c.fillStyle = g; c.fillRect(0, 0, 128, 128);
  })();
  function drawSteam(dish, strength, dt, time) {
    pen.clearRect(0, 0, steam.width, steam.height);
    if (!dish || !dish.steamAt || !dish.steamAt[3] || strength < 0.02) return;
    const unit = Math.min(W, H * 1.2) / 3;
    puffs.forEach((q) => {
      q.life += dt / 5200;
      if (q.life > 1) { q.life -= 1; q.side = Math.random() - 0.5; }
      const sway = Math.sin(time / 1300 + q.seed + q.life * 5) * 0.03 * (0.4 + q.life);
      const x = dish.steamAt[0] / 3 + q.side * 0.3 * (dish.steamAt[2] / 3) + sway * unit;
      const y = dish.steamAt[1] / 3 - q.life * 0.42 * unit;
      const wide = unit * (0.07 + q.life * 0.19) * q.size;
      pen.globalAlpha = Math.sin(Math.PI * q.life) * 0.5 * strength * dish.steamAt[3];
      pen.drawImage(puff, x - wide / 2, y - wide, wide, wide * 2);
    });
  }
  let ticking = 0; let previous = 0; let onScreen = true;
  function tick(time) {
    ticking = 0;
    const dt = Math.min(64, time - (previous || time - 16)); previous = time;
    lookX += (aimX - lookX) * (1 - Math.exp(-dt / 260));
    lookY += (aimY - lookY) * (1 - Math.exp(-dt / 260));
    if (moving) wipe(time);
    const dish = dishes[now];
    if (dish && dish.el) {
      // The camera arrives close, pulls back, then keeps drifting slowly.
      const since = Math.max(0, time - (arrivedAt || time));
      const settle = Math.pow(1 - clamp(since / 2600), 3);
      const zoom = serve.real ? 1.004 + settle * 0.09 : 1.012 + settle * 0.13 + Math.sin(since / 5200) * 0.012;
      let shake = 0; let clock = time - arrivedAt;
      if (serve.real && servedAt && dish.el.serve) {
        clock = Math.min(time - servedAt, 9e4); serve.aim.x = aimX; serve.aim.y = aimY;
        shake = serve.show(dish.el.serve, clock, true, dt, time);
        clock -= serve.lastLanding(dish.el.serve.plan) - 500;
      } else if (servedAt && dish.el.serve && time - servedAt > serve.length(dish.el.serve.plan) + 2500) clock = 1e6; // all at rest
      else if (servedAt && dish.el.serve) {
        crumbPen.clearRect(0, 0, W, H);
        clock = time - servedAt;
        shake = serve.show(dish.el.serve, clock, crumbPen, dt, time);
        clock -= serve.lastLanding(dish.el.serve.plan) - 500;
      }
      dish.el.camera.style.transform = `translateY(${shake * 7}px) scale(${zoom}) rotate(${settle * -1.6 + shake * 0.12}deg)`;
      dish.el.room.style.transform = `translate(${lookX * 8}px, ${lookY * 5}px) scale(1.02)`;
      dish.el.word.style.transform = `translate(${lookX * 14}px, ${lookY * 8 - Math.abs(shake) * 9}px)`;
      if (!moving && !(serve.real && dish.el.serve)) { dish.el.food.style.transform = `translate(${-lookX * 16}px, ${-lookY * 9}px)`; crumbs.style.transform = dish.el.food.style.transform; }
      drawSteam(dish, servedAt || !dish.falls ? clamp((clock - 500) / 900) : 0, dt, time);
    }
    request();
  }
  function request() { if (!still && !ticking && onScreen && !document.hidden) ticking = window.requestAnimationFrame(tick); }
  new IntersectionObserver((entries) => { onScreen = entries[0].isIntersecting; if (!onScreen && !moving) previous = 0; request(); }).observe(stage);
  document.addEventListener('visibilitychange', () => { previous = 0; request(); });
  stage.addEventListener('pointermove', (event) => {
    if (event.pointerType !== 'mouse') return;
    aimX = event.clientX / window.innerWidth - 0.5; aimY = event.clientY / window.innerHeight - 0.5;
  }, { passive: true });

  // ---------- controls: picker, arrows, keys, swipe, the list below ----------
  list.addEventListener('click', (event) => { const tab = event.target.closest('.mf-pick'); if (tab) show(Number(tab.dataset.index)); });
  stage.querySelectorAll('[data-go]').forEach((button) => button.addEventListener('click', () => show(now + Number(button.dataset.go), Number(button.dataset.go))));
  document.addEventListener('keydown', (event) => {
    if ((event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') || !onScreen || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.target.closest('input, textarea, select, .ao-drawer, .modal')) return;
    const way = event.key === 'ArrowRight' ? 1 : -1;
    event.preventDefault();
    show(now + way, way);
  });
  let down = null;
  stage.addEventListener('pointerdown', (event) => { down = event.target.closest('.mf-dishes') ? null : [event.clientX, event.clientY]; });
  window.addEventListener('pointerup', (event) => {
    if (!down) return;
    const x = event.clientX - down[0]; const y = event.clientY - down[1]; down = null;
    if (Math.abs(x) > 45 && Math.abs(x) > Math.abs(y)) show(now + (x < 0 ? 1 : -1), x < 0 ? 1 : -1);
  });
  window.addEventListener('pointercancel', () => { down = null; });
  grid.addEventListener('click', (event) => {
    const card = event.target.closest('.food-card');
    if (!card || event.target.closest('button, a')) return;
    const index = Array.from(grid.querySelectorAll('.food-card')).indexOf(card);
    window.scrollTo({ top: 0, behavior: still ? 'auto' : 'smooth' });
    show(index);
  });

  // ---------- start, when today's menu has loaded ----------
  document.addEventListener('menu:ready', (event) => {
    const { items = [], allergyWarnings = {} } = event.detail;
    if (!items.length) { stage.classList.add('is-empty'); return; }
    locked = Boolean(event.detail.locked); warnings = allergyWarnings; favourites = event.detail.favourites || [];
    dishes = items.map(plan);
    list.replaceChildren(...dishes.map((dish, i) => {
      const tab = make('button', 'mf-pick'); tab.type = 'button'; tab.dataset.index = i;
      const img = picture(dish.photo, dish.studio ? '' : 'is-round', tab); img.width = 62; img.height = 46;
      const words = make('span', '', tab);
      make('strong', '', words).textContent = dish.name;
      if (dish.price > 0) make('span', '', words).textContent = money(dish.price);
      return tab;
    }));
    make('i', 'mf-line', list);
    // Photos in the list below match the scenes.
    grid.querySelectorAll('.food-card').forEach((card, i) => { const img = card.querySelector('img'); if (img && dishes[i] && dishes[i].studio) { img.src = dishes[i].photo; img.classList.add('is-studio'); card.style.setProperty('--room', ROOMS[dishes[i].room].room); } });
    panel.hidden = false;
    let wanted = '';
    try { wanted = decodeURIComponent(window.location.hash.slice(1)).toLowerCase(); } catch (error) { /* not a dish link */ }
    const first = wanted ? dishes.findIndex((dish) => dish.name.toLowerCase().includes(wanted)) : 0;
    const begin = () => { measure(); show(Math.max(0, first), 1); prepareNext(); };
    const ready = real.then((three) => { if (three) serve = three; else serve.preload(); });
    if (document.fonts) Promise.all([ready, Promise.race([document.fonts.load('100px "Rozha One"', 'Aa'), new Promise((done) => { window.setTimeout(done, 1200); })])]).then(begin, begin);
    else ready.then(begin);
  });
  window.addEventListener('hashchange', () => {
    const wanted = decodeURIComponent(window.location.hash.slice(1)).toLowerCase();
    const index = dishes.findIndex((dish) => dish.name.toLowerCase().includes(wanted));
    if (wanted && index >= 0) show(index);
  });
  measure();
  window.addEventListener('resize', measure);
  if ('ResizeObserver' in window) new ResizeObserver(measure).observe(document.querySelector('.public-header'));
})();
