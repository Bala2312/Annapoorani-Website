// How a dish is served on the Menu page: an empty banana leaf, the food falls on it,
// bounces and scatters its own crumbs, then sambar and chutney are ladled at the side.
// Used by js/menu-film.js. Everything follows one clock, in milliseconds.
window.menuServe = (function () {
  const PICTURES = '/assets/images/leaf-serve/';
  const LEAF = 606 / 1442; // height of the leaf photo for a width of 1
  /* Positions are fractions of the leaf photo: x is the centre, y where the piece touches
     the leaf (pools: their centre), w the width as a share of the leaf. ratio is width / height.
     after: when a piece starts to fall. crumbs: cells of crumbs.webp (6 x 4, counted from 0). */
  const SERVE = {
    idli: {
      pieces: [{ img: 'idli1', x: 0.34, y: 0.84, w: 0.25, ratio: 447 / 326, spin: -16 }, { img: 'idli2', x: 0.515, y: 0.95, w: 0.25, ratio: 446 / 326, spin: 14, after: 260 }],
      pools: [{ img: 'sambar', x: 0.77, y: 0.68, w: 0.24 }, { img: 'coconut', x: 0.6, y: 0.33, w: 0.16 }, { img: 'tomato', x: 0.185, y: 0.44, w: 0.13 }],
      crumbs: [12, 13, 14, 15, 16, 17], count: 15, size: 0.02,
    },
    dosa: {
      pieces: [{ img: 'dosa', x: 0.43, y: 0.93, w: 0.64, ratio: 1409 / 683, spin: 9 }],
      pools: [{ img: 'sambar', x: 0.795, y: 0.74, w: 0.23 }, { img: 'coconut', x: 0.29, y: 0.3, w: 0.16 }, { img: 'tomato', x: 0.885, y: 0.4, w: 0.12 }],
      crumbs: [6, 7, 8, 9, 10, 11], count: 34, size: 0.03,
    },
    pongal: {
      pieces: [{ img: 'pongal', x: 0.45, y: 0.94, w: 0.37, ratio: 708 / 531, spin: 5 }],
      pools: [{ img: 'sambar', x: 0.785, y: 0.7, w: 0.24 }, { img: 'coconut', x: 0.19, y: 0.5, w: 0.15 }],
      crumbs: [22, 22, 21, 22, 16], count: 26, size: 0.018, shower: true,
    },
    parotta: {
      pieces: [{ img: 'parotta1', x: 0.4, y: 0.95, w: 0.37, ratio: 606 / 435, spin: -14 }, { img: 'parotta2', x: 0.415, y: 0.84, w: 0.36, ratio: 609 / 429, spin: 16, after: 230 }, { img: 'parotta1', x: 0.395, y: 0.73, w: 0.35, ratio: 606 / 435, spin: -12, after: 460 }],
      pools: [{ img: 'salna', x: 0.775, y: 0.68, w: 0.27 }],
      crumbs: [0, 1, 2, 3, 4, 5], count: 22, size: 0.032,
    },
    lemon: {
      pieces: [{ img: 'lemon', x: 0.48, y: 0.96, w: 0.42, ratio: 730 / 550, spin: -5 }],
      pools: [],
      crumbs: [19, 19, 18, 20, 19, 20], count: 44, size: 0.02, shower: true,
    },
  };
  // What is poured: ladle, colour of the stream, its edge, thickness.
  const POURS = {
    sambar: ['ladle-sambar', '#c9731c', '#8d4309', 0.011], salna: ['ladle-sambar', '#b5451a', '#7a2408', 0.012],
    coconut: ['ladle-coconut', '#efe9da', '#bdb49c', 0.015], tomato: ['ladle-sambar', '#c93418', '#84190a', 0.014],
  };
  const FALL = 430; const POUR = 760; const NEXT = 620;
  const crumbSheet = new Image();
  const clamp = (v) => Math.min(1, Math.max(0, v));
  const out = (v) => 1 - Math.pow(1 - clamp(v), 3);
  const add = (tag, className, parent) => { const el = document.createElement(tag); el.className = className; parent.append(el); return el; };
  const photo = (src, className, parent) => { const el = add('img', className, parent); el.alt = ''; el.draggable = false; el.src = src; return el; };

  // An uploaded photo falls on the leaf in one piece, with the crumbs of its kind.
  function planFor(known, kind, shape, src) {
    if (SERVE[known]) return SERVE[known];
    const like = SERVE[kind] || {};
    const w = Math.min(0.62, 0.37 * shape.ratio);
    return { pieces: [{ src, x: 0.5, y: 0.96, w, ratio: shape.ratio, spin: 8, trim: shape.trim, plate: shape.plate }], pools: [], crumbs: like.crumbs || [], count: 18, size: like.size || 0.02 };
  }
  // Top of the food and bottom of the leaf, in leaf widths.
  function outline(plan) {
    const top = Math.min(0, ...plan.pieces.map((p) => p.y * LEAF - p.w / p.ratio));
    return { top, ratio: 1 / (LEAF - top) };
  }

  // Widest leaf, in screen widths, that keeps all the food on a narrow screen.
  function fit(plan, squeeze) {
    const far = Math.max(...[...plan.pieces, ...plan.pools].map((p) => Math.abs(p.x - 0.5) * squeeze + p.w / 2));
    return Math.min(1.42, 0.48 / far);
  }

  function build(layer, plan) {
    layer.replaceChildren();
    const box = add('div', 'mf-serve', layer);
    const leaf = photo(`${PICTURES}leaf.webp`, 'mf-leaf', box);
    const pools = plan.pools.map((pool) => photo(`${PICTURES}${pool.img}.webp`, 'mf-pool', box));
    const pieces = plan.pieces.map((piece) => {
      const shadow = add('div', 'mf-shadow', box);
      const holder = add('div', 'mf-piece', box);
      const img = photo(piece.src || `${PICTURES}${piece.img}.webp`, piece.plate ? 'is-plate' : '', holder);
      return { shadow, holder, img };
    });
    const ladles = plan.pools.map((pool) => photo(`${PICTURES}${POURS[pool.img][0]}.webp`, 'mf-ladle', box));
    return { plan, box, leaf, pools, pieces, ladles, bits: [], images: [leaf, ...pools, ...pieces.map((p) => p.img), ...ladles] };
  }

  // left, top: where the leaf photo starts on the stage; L: its width. squeeze pulls things in on phones.
  function place(it, left, top, L, squeeze) {
    Object.assign(it, { left, top, L });
    it.at = (x) => (0.5 + (x - 0.5) * squeeze) * L;
    it.box.style.cssText = `left:${left}px;top:${top}px;width:${L}px;height:${L * LEAF}px`;
    it.plan.pools.forEach((pool, i) => {
      const w = pool.w * L; const el = it.pools[i];
      el.style.width = `${w}px`; el.style.left = `${it.at(pool.x) - w / 2}px`; el.style.top = `${pool.y * LEAF * L - w * 0.265}px`;
      const ladle = it.ladles[i]; const size = L * 0.24;
      ladle.style.width = `${size}px`;
      // The lip of the ladle is at 7% / 98% of its photo.
      ladle.style.left = `${it.at(pool.x) - size * 0.07}px`; ladle.style.top = `${pool.y * LEAF * L - L * 0.2 - size * 1.165}px`;
    });
    it.plan.pieces.forEach((piece, i) => {
      const w = piece.w * L; const h = w / piece.ratio; const { holder, img, shadow } = it.pieces[i];
      holder.style.cssText = `width:${w}px;height:${h}px;left:${it.at(piece.x) - w / 2}px;top:${piece.y * LEAF * L - h}px`;
      shadow.style.cssText = `width:${w * 1.12}px;height:${w * 0.34}px;left:${it.at(piece.x) - w * 0.53}px;top:${piece.y * LEAF * L - w * 0.27}px`;
      if (piece.trim) { const [tx, ty, tw, th] = piece.trim; img.style.cssText = `position:absolute;width:${w / tw}px;height:${h / th}px;left:${(-tx * w) / tw}px;top:${(-ty * h) / th}px`; }
    });
  }

  const landing = (piece) => (piece.after || 0) + FALL;
  const lastLanding = (plan) => Math.max(...plan.pieces.map(landing));
  const pourStart = (plan, i) => lastLanding(plan) + 240 + i * NEXT;
  const length = (plan) => pourStart(plan, Math.max(0, plan.pools.length - 1)) + POUR + 700;

  // ---------- crumbs ----------
  function scatter(it, piece, strength) {
    const { plan, L } = it;
    if (!plan.crumbs.length) return;
    const many = Math.round(plan.count * strength);
    for (let i = 0; i < many; i += 1) {
      const side = Math.random() * 2 - 1;
      const reach = Math.sign(side) * Math.pow(Math.abs(side), 0.6);
      it.bits.push({
        cell: plan.crumbs[Math.floor(Math.random() * plan.crumbs.length)],
        x: it.at(piece.x) + reach * piece.w * L * 0.5, y: piece.y * LEAF * L - L * 0.015,
        vx: reach * L * (0.1 + Math.random() * 0.42), vy: -L * (0.22 + Math.random() * 0.62),
        floor: LEAF * L * Math.min(0.985, piece.y - 0.1 + Math.random() * 0.15),
        size: plan.size * L * (0.5 + Math.random() * 0.85), turn: Math.random() * 6.3, spin: (Math.random() - 0.5) * 16, hops: 0, fade: 1,
      });
    }
  }
  // Loose grains that rain down just before a heap of rice lands.
  function shower(it, piece) {
    const { plan, L } = it;
    for (let i = 0; i < 46; i += 1) {
      const across = Math.random() * 2 - 1;
      it.bits.push({
        cell: plan.crumbs[Math.floor(Math.random() * plan.crumbs.length)],
        x: it.at(piece.x) + across * piece.w * L * 0.55, y: -it.top - L * (0.02 + Math.random() * 0.45),
        vx: across * L * 0.05, vy: L * (0.5 + Math.random() * 0.5),
        floor: LEAF * L * Math.min(0.985, piece.y - 0.16 + Math.random() * 0.2),
        size: plan.size * L * (0.5 + Math.random() * 0.7), turn: Math.random() * 6.3, spin: (Math.random() - 0.5) * 12, hops: 0, fade: 1,
      });
    }
  }
  function moveBits(it, pen, dt) {
    const { L } = it; const s = dt / 1000;
    it.bits = it.bits.filter((b) => b.fade > 0);
    it.bits.forEach((b) => {
      if (!b.rest) {
        b.vy += L * 2.5 * s; b.x += b.vx * s; b.y += b.vy * s; b.turn += b.spin * s;
        if (b.vy > 0 && b.y >= b.floor) {
          b.y = b.floor; b.hops += 1;
          if (b.hops > 2 || b.vy < L * 0.12) b.rest = true; else { b.vy *= -0.3; b.vx *= 0.45; b.spin *= 0.4; }
        }
      } else if (b.x < L * 0.1 || b.x > L * 0.97) b.fade -= dt / 500; // off the leaf
      if (!crumbSheet.naturalWidth) return;
      pen.save();
      pen.globalAlpha = clamp(b.fade);
      pen.translate(it.left + b.x, it.top + b.y);
      if (b.rest) { pen.fillStyle = 'rgba(8,24,4,0.3)'; pen.beginPath(); pen.ellipse(1, b.size * 0.22, b.size * 0.42, b.size * 0.17, 0, 0, 7); pen.fill(); pen.scale(1, 0.72); }
      pen.rotate(b.turn);
      if (b.colour) { pen.fillStyle = b.colour; pen.beginPath(); pen.ellipse(0, 0, b.size * 0.34, b.size * 0.26, 0, 0, 7); pen.fill(); }
      else pen.drawImage(crumbSheet, (b.cell % 6) * 96, Math.floor(b.cell / 6) * 96, 96, 96, -b.size / 2, -b.size / 2, b.size, b.size);
      pen.restore();
    });
  }

  // ---------- pouring ----------
  function pour(it, i, t, pen, now) {
    const pool = it.plan.pools[i]; const [, colour, edge, thick] = POURS[pool.img]; const { L } = it;
    const ladle = it.ladles[i]; const el = it.pools[i];
    const come = out(t / 260); const go = clamp((t - POUR - 120) / 320);
    const shown = t > 0 && go < 1;
    ladle.style.visibility = shown ? 'visible' : 'hidden';
    if (shown) {
      const back = (1 - come) + go * go;
      ladle.style.transform = `translate(${back * L * 0.16}px, ${-back * L * 0.3}px) rotate(${back * 34}deg)`;
      ladle.style.opacity = clamp(come * 2) * (1 - go);
    }
    const wet = clamp((t - 330) / (POUR - 200));
    el.style.visibility = wet > 0 ? 'visible' : 'hidden';
    if (wet > 0) {
      const grow = 0.16 + 0.84 * out(wet);
      const wobble = t < POUR + 500 ? Math.sin(t / 46) * 0.022 * (1 - clamp((t - POUR) / 500)) : 0;
      el.style.transform = `scale(${grow + wobble}, ${grow - wobble})`;
      el.style.opacity = clamp(wet * 6);
    }
    if (!pen || t < 190 || t > POUR + 260) return;
    const x = it.left + it.at(pool.x); const from = it.top + pool.y * LEAF * L - L * 0.2; const to = it.top + pool.y * LEAF * L;
    const head = from + (to - from) * Math.pow(clamp((t - 190) / 150), 1.6);
    const tail = from + (to - from) * Math.pow(clamp((t - POUR) / 220), 1.6);
    if (head - tail < 1) return;
    const half = (y) => thick * L * (1.15 - 0.45 * ((y - from) / (to - from))) * (1 + Math.sin(y / 9 - now / 38) * 0.1);
    const sway = (y) => Math.sin(now / 90 + y / 40) * L * 0.0016;
    const path = (k) => { pen.beginPath(); for (let y = tail; y <= head; y += 4) pen.lineTo(x + sway(y) - half(y) * k, y); for (let y = head; y >= tail; y -= 4) pen.lineTo(x + sway(y) + half(y) * k, y); pen.closePath(); };
    const shade = pen.createLinearGradient(x - thick * L, 0, x + thick * L, 0);
    shade.addColorStop(0, edge); shade.addColorStop(0.35, colour); shade.addColorStop(0.6, colour); shade.addColorStop(1, edge);
    pen.fillStyle = shade; path(1); pen.fill();
    pen.fillStyle = 'rgba(255,250,225,0.4)'; pen.save(); pen.translate(-thick * L * 0.35, 0); path(0.14); pen.fill(); pen.restore();
    if (head >= to - 1 && Math.random() < 0.35 && t < POUR) {
      const side = Math.random() * 2 - 1;
      it.bits.push({ colour, x: it.at(pool.x), y: pool.y * LEAF * L, vx: side * L * 0.16, vy: -L * (0.12 + Math.random() * 0.22), floor: LEAF * L * Math.min(0.97, pool.y + (Math.random() - 0.3) * 0.14), size: L * (0.006 + Math.random() * 0.01), turn: 0, spin: 0, hops: 2, fade: 1 });
    }
  }

  // Draws the moment t. Returns how hard the table shakes right now (-1 to 1).
  function show(it, t, pen, dt, now) {
    const { plan, L } = it;
    let shake = 0;
    if (t < (it.clock ?? 0)) { it.bits = []; it.hit = []; it.rained = false; }
    it.clock = t; it.hit = it.hit || [];
    plan.pieces.forEach((piece, i) => {
      const { holder, shadow } = it.pieces[i];
      const start = piece.after || 0; const since = t - landing(piece);
      const high = it.top + piece.y * LEAF * L + L * 0.1; // from above the screen
      const fall = clamp((t - start) / FALL);
      holder.style.visibility = t < start ? 'hidden' : 'visible';
      let y = -high * (1 - fall * fall); let sx = 1; let sy = 1; let turn = piece.spin * (1 - fall);
      if (since < 0) { sy = 1.05; sx = 0.97; } else {
        const squash = 0.17 * Math.exp(-since / 110) * Math.cos(since / 52);
        y = -Math.abs(Math.sin((since / 250) * Math.PI)) * L * 0.045 * Math.exp(-since / 150);
        sy = 1 - squash; sx = 1 + squash * 0.5; turn = piece.spin * 0.14 * Math.exp(-since / 160) * Math.sin(since / 60);
        if (since < 900) shake += Math.exp(-since / 150) * Math.cos(since / 34);
        // Lower pieces are pressed when the next one lands on them.
        plan.pieces.slice(i + 1).forEach((other) => { const s = t - landing(other); if (s > 0 && s < 700) sy -= 0.08 * Math.exp(-s / 110) * Math.cos(s / 50); });
        if (pen && !it.hit[i]) { it.hit[i] = true; if (since < 400) scatter(it, piece, i ? 0.8 : 1); }
      }
      holder.style.transform = `translateY(${y}px) rotate(${turn}deg) scale(${sx}, ${sy})`;
      shadow.style.opacity = Math.pow(fall, 3) * 0.75;
      shadow.style.transform = `scale(${1.5 - 0.5 * fall})`;
    });
    if (plan.shower && pen && !it.rained && t > 0) { it.rained = true; if (t < 300) shower(it, plan.pieces[0]); }
    it.leaf.style.transform = `translateY(${shake * L * 0.005}px) scale(1, ${1 - shake * 0.035}) rotate(${shake * 0.35}deg)`;
    plan.pools.forEach((pool, i) => pour(it, i, t - pourStart(plan, i), pen, now));
    if (pen) moveBits(it, pen, dt);
    return Math.max(-1, Math.min(1, shake));
  }

  function preload() { crumbSheet.src = `${PICTURES}crumbs.webp`; }
  return { planFor, outline, fit, build, place, show, length, lastLanding, preload, LEAF, thumbs: { dosa: `${PICTURES}dosa.webp` } };
})();
