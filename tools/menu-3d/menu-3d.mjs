// The Menu page's food in real 3D: a banana leaf, the dish that falls on it, its crumbs,
// and sambar and chutney poured from brass ladles. Drawn with three.js on one canvas.
// js/menu-film.js drives it with the same calls as js/menu-serve.js (the flat version,
// still used when a device has no WebGL). Build: see README.md in this folder.
import * as T from 'three';

const PICTURES = '/assets/images/menu-3d/';
const FALL = 520; const POUR = 1050; const NEXT = 760; const HIGH = 7.5; const LIP = 2.1;
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const smooth = (v) => { const k = clamp(v); return k * k * (3 - 2 * k); };
const out = (v) => 1 - Math.pow(1 - clamp(v), 3);
const mix = (a, b, k) => a + (b - a) * k;
// The same "random" numbers every time, so that a dish always looks the same.
let seed = 7;
const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
const hash = (x, y, z) => { const s = Math.sin(x * 127.1 + y * 311.7 + z * 74.7) * 43758.5453; return s - Math.floor(s); };
function noise(x, y, z = 0) {
  const X = Math.floor(x); const Y = Math.floor(y); const Z = Math.floor(z);
  const u = smooth(x - X); const v = smooth(y - Y); const w = smooth(z - Z);
  const plane = (k) => mix(mix(hash(X, Y, k), hash(X + 1, Y, k), u), mix(hash(X, Y + 1, k), hash(X + 1, Y + 1, k), u), v);
  return mix(plane(Z), plane(Z + 1), w) * 2 - 1;
}

/* Where things go. Units: the leaf is 10.6 wide and 4.7 deep, centre 0,0; +z is towards
   the visitor. wide: laptops, tall: phones (a shorter piece of leaf). at: [x, z]. */
const SERVE = {
  idli: {
    pieces: [{ make: 'idli', at: [-1.7, 0.2], tall: [-1.02, -0.2], turn: 0.4 }, { make: 'idli', at: [0.5, 0.62], tall: [1.0, 0.1], turn: 2, after: 280 }],
    pools: [{ of: 'sambar', at: [3.2, 0.85], tall: [0.95, 1.65], r: 1.16 }, { of: 'coconut', at: [2.15, -1.25], tall: [0.1, -1.6], r: 0.8 }, { of: 'tomato', at: [-3.5, -0.35], tall: [-1.35, 1.7], r: 0.72 }],
    bits: { kind: 'crumb', colour: ['#fffaf0', '#f3ead6'], count: 26, size: 0.055 },
  },
  dosa: {
    pieces: [{ make: 'dosa', at: [-0.95, -0.62], tall: [0, -0.5], turn: 0.06, small: 0.82 }],
    pools: [{ of: 'sambar', at: [3.45, 0.55], tall: [1.2, 1.5], r: 1.12 }, { of: 'coconut', at: [1.0, 1.35], tall: [-0.35, 1.95], r: 0.8 }, { of: 'tomato', at: [-1.35, 1.38], tall: [-1.6, 1.2], r: 0.72 }],
    bits: { kind: 'shard', colour: ['#c9742a', '#e0a04c', '#8f4716'], count: 70, size: 0.13 },
  },
  pongal: {
    pieces: [{ make: 'pongal', at: [-0.8, 0.2], tall: [0, -0.45], turn: 0 }],
    pools: [{ of: 'sambar', at: [2.95, 0.55], tall: [0.95, 1.8], r: 1.16 }, { of: 'coconut', at: [-3.5, 0.1], tall: [-1.05, 1.75], r: 0.8 }],
    bits: { kind: 'grain', colour: ['#f3e3a4', '#fff3c9', '#2a1d10'], count: 60, size: 0.07 },
  },
  parotta: {
    pieces: [{ make: 'parotta', at: [-0.95, 0.35], tall: [-0.1, -0.75], turn: 0.3 }, { make: 'parotta', at: [-0.8, 0.28], tall: [0, -0.8], turn: 2.2, after: 260, up: 0.36 }, { make: 'parotta', at: [-1.02, 0.34], tall: [-0.15, -0.74], turn: 4.1, after: 520, up: 0.72 }],
    pools: [{ of: 'salna', at: [3.1, 0.45], tall: [0.7, 1.6], r: 1.28 }],
    bits: { kind: 'flake', colour: ['#e9b866', '#f6dda0', '#b8702a'], count: 64, size: 0.2 },
  },
  lemon: {
    pieces: [{ make: 'lemon', at: [0, 0.2], tall: [0, 0.1], turn: 0 }], pools: [],
    bits: { kind: 'grain', colour: ['#f6cf2e', '#ffe36b'], count: 46, size: 0.08 }, rain: true,
  },
};
const LIQUID = {
  sambar: { map: 'sambar', tint: '#d9d2a8', stream: '#a8641c', rough: 0.2, thick: 0.1, width: 0.1, curl: 0.004 },
  salna: { map: 'tomato', tint: '#c8a070', stream: '#8a3a12', rough: 0.14, thick: 0.1, width: 0.11, curl: 0.006 },
  coconut: { map: 'coconut', tint: '#ffffff', stream: '#eee9dc', rough: 0.5, thick: 0.2, width: 0.13, curl: 0.03 },
  tomato: { map: 'tomato', tint: '#ffffff', stream: '#b32c12', rough: 0.34, thick: 0.18, width: 0.12, curl: 0.03 },
};

let renderer; let scene; let camera; let table; let key; let rim; let leaves = {}; let maps = {}; let canvas;
let W = 1; let H = 1; let dpr = 1; let phone = false; let current = null; let small = false;
const aim = { x: 0, y: 0 };
const wave = { value: new T.Vector4(0, 0, 0, 0) }; // x, z, strength, time of the last landing

// ---------- helpers ----------
function load(name) {
  return new Promise((done, fail) => {
    const img = new Image();
    img.onload = () => {
      const map = new T.Texture(img); map.colorSpace = T.SRGBColorSpace; map.wrapS = map.wrapT = T.MirroredRepeatWrapping;
      map.anisotropy = 8; map.needsUpdate = true;
      const bump = new T.Texture(img); bump.wrapS = bump.wrapT = T.MirroredRepeatWrapping; bump.anisotropy = 4; bump.needsUpdate = true;
      const c = document.createElement('canvas'); c.width = c.height = 256;
      const pen = c.getContext('2d', { willReadFrequently: true }); pen.filter = 'blur(1px)'; pen.drawImage(img, 0, 0, 256, 256);
      const data = pen.getImageData(0, 0, 256, 256).data;
      // Brightness of the photo at u, v: bright parts are higher.
      const tall = (u, v) => { const i = ((Math.floor(clamp(1 - v) * 255) * 256) + Math.floor(clamp(u) * 255)) * 4; return (data[i] * 0.35 + data[i + 1] * 0.45 + data[i + 2] * 0.2) / 255; };
      maps[name] = { map, bump, tall }; done();
    };
    img.onerror = fail;
    img.src = (window.menu3dPictures && window.menu3dPictures[name]) || `${PICTURES}${name}.webp`;
  });
}
const skin = (name, more = {}) => new T.MeshPhysicalMaterial({ map: maps[name].map, bumpMap: maps[name].bump, bumpScale: 1, roughness: 0.6, ...more });
function mesh(geometry, material, parent, shade = true) {
  const m = new T.Mesh(geometry, material); m.castShadow = shade; m.receiveShadow = true; if (parent) parent.add(m); return m;
}
// A grid of a x b points; place(u, v) returns [x, y, z, texture u, texture v].
function sheet(a, b, place) {
  const pos = []; const uv = []; const index = [];
  for (let j = 0; j <= b; j += 1) for (let i = 0; i <= a; i += 1) { const p = place(i / a, j / b); pos.push(p[0], p[1], p[2]); uv.push(p[3], p[4]); }
  for (let j = 0; j < b; j += 1) for (let i = 0; i < a; i += 1) { const k = j * (a + 1) + i; index.push(k, k + a + 1, k + 1, k + 1, k + a + 1, k + a + 2); }
  const g = new T.BufferGeometry();
  g.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); g.setIndex(index); g.computeVertexNormals();
  return g;
}
// Round things are sheets whose two sides meet; this makes the seam invisible.
function seam(g, a, b) {
  const n = g.attributes.normal;
  for (let j = 0; j <= b; j += 1) {
    const p = j * (a + 1); const q = p + a;
    const v = new T.Vector3(n.getX(p) + n.getX(q), n.getY(p) + n.getY(q), n.getZ(p) + n.getZ(q)).normalize();
    n.setXYZ(p, v.x, v.y, v.z); n.setXYZ(q, v.x, v.y, v.z);
  }
  return g;
}
const round = (a, b, place) => seam(sheet(a, b, (u, v) => place(u * Math.PI * 2, v)), a, b);

// ---------- banana leaf ----------
const LEAF = { wide: { long: 10.6, deep: 4.7 }, tall: { long: 5.7, deep: 5.6 } };
const leafSize = () => LEAF[phone ? 'tall' : 'wide'];
function half(x, size) { // half the width of the leaf at x; the right end narrows to a tip
  const k = (x / size.long + 0.5);
  return (size.deep / 2) * (1 - 0.1 * Math.pow(1 - k, 2)) * Math.sqrt(1 - Math.pow(clamp((k - 0.72) / 0.283), 2.6)) + 0.02;
}
function ground(x, z, size = leafSize()) {
  const t = clamp(Math.abs(z) / (size.deep / 2), 0, 1.2);
  return 0.13 * Math.pow(t, 0.8) - 0.16 * Math.pow(t, 3.5) + 0.045 * Math.sin(x * 1.25 + (z > 0 ? 0.6 : 2.2)) * t * t - 0.03 * Math.exp(-z * z * 60);
}
function makeLeaf(size) {
  const g = sheet(160, 56, (u, v) => {
    const x = (u - 0.5) * size.long; const s = v * 2 - 1;
    let w = half(x, size);
    w *= 1 + 0.012 * noise(x * 5, s > 0 ? 1 : 9) + 0.006 * noise(x * 16, s > 0 ? 3 : 6);
    // two small tears, as real leaves have
    [[-0.31, 1, 0.16], [0.2, -1, 0.12]].forEach(([at, side, deep]) => { const d = Math.abs(x / size.long - at - (Math.abs(s) - 1) * 0.02); if (s * side > 0 && d < 0.006) w *= 1 - deep * (1 - d / 0.006); });
    const z = s * w; const end = u < 0.5 ? 0.02 * noise(s * 6, 4) : 0;
    const droop = -0.1 * Math.pow(Math.abs(u - 0.5) * 2, 6);
    return [x + end, ground(x, z, size) + droop + 0.012 * Math.sin(x * 9 - Math.abs(s) * 4) * Math.abs(s), z, 0.5 + x / 9.6, 0.5 - z / (size.deep * 1.1)];
  });
  const material = skin('leaf', { side: T.DoubleSide, roughness: 0.42, bumpScale: 2.2, clearcoat: 0.45, clearcoatRoughness: 0.32, color: '#8fa08c' });
  // A ripple runs through the leaf when something lands on it.
  material.onBeforeCompile = (shader) => {
    shader.uniforms.wave = wave;
    shader.vertexShader = shader.vertexShader.replace('#include <common>', '#include <common>\nuniform vec4 wave;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nfloat far = distance(position.xz, wave.xy);\ntransformed.y += wave.z * smoothstep(1.2, 3.2, far) * sin(far * 2.6 - wave.w * 17.0) * exp(-wave.w * 4.5) * 0.17;');
  };
  const group = new T.Group(); mesh(g, material, group);
  const rib = round(10, 60, (a, v) => { const x = (v - 0.5) * size.long * 0.985; const r = 0.075 * (1 - v * 0.75); return [x, ground(x, 0, size) + 0.015 + Math.sin(a) * r * 0.75, -Math.cos(a) * r, v * 3, a]; });
  mesh(rib, new T.MeshPhysicalMaterial({ color: '#b4cf78', roughness: 0.4, clearcoat: 0.4, side: T.DoubleSide }), group);
  // drops of water: the leaf has just been rinsed
  const drops = new T.InstancedMesh(new T.SphereGeometry(1, 10, 6), new T.MeshPhysicalMaterial({ color: '#dcefd0', roughness: 0.03, transparent: true, opacity: 0.42, clearcoat: 1, envMapIntensity: 1.6 }), 70);
  const o = new T.Object3D();
  for (let i = 0; i < 70; i += 1) { const x = (rnd() - 0.5) * size.long * 0.9; const z = (rnd() * 2 - 1) * half(x, size) * 0.9; const s = 0.018 + rnd() * rnd() * 0.055; o.position.set(x, ground(x, z, size) + s * 0.2, z); o.scale.set(s, s * 0.5, s); o.updateMatrix(); drops.setMatrixAt(i, o.matrix); }
  group.add(drops);
  return group;
}

// ---------- small garnish shapes ----------
const shapes = {};
function garnish() {
  const leafShape = sheet(8, 10, (u, v) => { const s = u * 2 - 1; const w = Math.pow(Math.sin(Math.PI * Math.pow(v, 0.8)), 0.9) * 0.27; return [s * w, 0.16 * Math.sin(v * 3) + 0.1 * Math.abs(s) * w * 3, v - 0.5, u, v]; });
  shapes.curry = [leafShape, new T.MeshPhysicalMaterial({ color: '#2c6a1c', roughness: 0.32, clearcoat: 0.6, side: T.DoubleSide })];
  shapes.cashew = [round(12, 16, (a, v) => { const t = (v - 0.5) * 2.7; const r = 0.2 * Math.sqrt(Math.max(0, 1 - Math.pow(Math.abs(v * 2 - 1), 3.2))) * (1 + 0.15 * t * 0.4); const R = 0.36 + Math.cos(a) * r; return [Math.cos(t) * R - 0.3, Math.sin(a) * r * 0.85, Math.sin(t) * R, a, v]; }), new T.MeshPhysicalMaterial({ color: '#efc480', roughness: 0.38, clearcoat: 0.35, side: T.DoubleSide })];
  shapes.chilli = [round(10, 24, (a, v) => { const r = 0.085 * Math.pow(1 - v, 0.5) * (1 + 0.12 * noise(a * 1.3, v * 9)) * smooth(v * 12 + 0.15); return [v * 1.5 - 0.75, 0.16 * Math.sin(v * 3) + Math.sin(a) * r, 0.25 * v * v + Math.cos(a) * r, a, v]; }), new T.MeshPhysicalMaterial({ color: '#8e130b', roughness: 0.22, clearcoat: 0.9, side: T.DoubleSide })];
  shapes.ball = [new T.SphereGeometry(0.5, 12, 8), new T.MeshPhysicalMaterial({ color: '#1d130d', roughness: 0.5, clearcoat: 0.25 })];
  shapes.nut = [new T.SphereGeometry(0.5, 14, 10).scale(0.74, 0.7, 1), new T.MeshPhysicalMaterial({ color: '#b4662b', roughness: 0.42, clearcoat: 0.4 })];
  const grain = new T.SphereGeometry(0.5, 7, 6).scale(0.34, 0.31, 1);
  shapes.rice = [grain, new T.MeshPhysicalMaterial({ color: '#ffffff', roughness: 0.36, clearcoat: 0.3, clearcoatRoughness: 0.4 })];
  shapes.lemon = [grain, new T.MeshPhysicalMaterial({ roughness: 0.36, clearcoat: 0.3, clearcoatRoughness: 0.4, emissive: '#8a6a00', emissiveIntensity: 0.34 })];
  shapes.soft = [new T.SphereGeometry(0.5, 10, 8).scale(0.55, 0.45, 0.95), new T.MeshPhysicalMaterial({ roughness: 0.5, clearcoat: 0.25, clearcoatRoughness: 0.5 })];
  shapes.crumb = [new T.IcosahedronGeometry(0.5, 1), new T.MeshStandardMaterial({ roughness: 0.85 })];
  shapes.grain = [grain, shapes.rice[1]];
  const chip = (w, bend) => sheet(5, 5, (u, v) => { const x = (u - 0.5) * (1 + 0.35 * noise(v * 3, 2)); const z = (v - 0.5) * w * (1 + 0.5 * noise(u * 3, 7)); return [x, bend * (x * x - 0.1) + 0.06 * noise(u * 4, v * 4), z, u, v]; });
  shapes.shard = [chip(0.8, 0.5), new T.MeshPhysicalMaterial({ roughness: 0.5, clearcoat: 0.25, side: T.DoubleSide })];
  shapes.flake = [chip(0.42, 1.0), new T.MeshPhysicalMaterial({ roughness: 0.48, clearcoat: 0.3, side: T.DoubleSide })];
  shapes.stick = [new T.CapsuleGeometry(0.16, 0.62, 4, 10).rotateZ(Math.PI / 2), new T.MeshPhysicalMaterial({ color: '#6b8f35', roughness: 0.35, clearcoat: 0.8 })];
  shapes.carrot = [new T.CylinderGeometry(0.2, 0.17, 0.2, 14), new T.MeshPhysicalMaterial({ color: '#e0701a', roughness: 0.35, clearcoat: 0.8 })];
}
// Puts copies of a shape on a surface. spots: [x, y, z, size, lean, turn]
function strew(shape, spots, parent, colours) {
  const many = new T.InstancedMesh(shapes[shape][0], shapes[shape][1], spots.length); const o = new T.Object3D(); const c = new T.Color();
  o.rotation.order = 'YXZ';
  spots.forEach((s, i) => { o.position.set(s[0], s[1], s[2]); o.scale.setScalar(s[3]); o.rotation.set(s[4], s[5], s[6] || 0); o.updateMatrix(); many.setMatrixAt(i, o.matrix); if (colours) many.setColorAt(i, c.set(colours[Math.floor(rnd() * colours.length)]).offsetHSL(0, 0, (rnd() - 0.5) * 0.06)); });
  many.castShadow = true; many.receiveShadow = true; parent.add(many); return many;
}

// ---------- the dishes ----------
const food = {
  idli() {
    const g = new T.Group(); const R = 1.12;
    // a soft lens: round on top, rounder rim, slightly flat below
    const shape = round(72, 44, (a, v) => {
      const t = v * Math.PI; const s = Math.sin(t); const c = Math.cos(t);
      const r = R * Math.pow(s, 0.72) * (1 + 0.012 * noise(Math.cos(a) * 2, Math.sin(a) * 2, v * 3));
      const y = (c > 0 ? 0.4 * Math.pow(c, 0.82) : -0.26 * Math.pow(-c, 0.7)) + 0.27;
      const q = 0.495 * Math.min(1, v * 1.75); const x = Math.sin(a) * r; const z = Math.cos(a) * r;
      const tu = 0.5 + Math.sin(a) * q; const tv = 0.5 - Math.cos(a) * q;
      const pit = (maps.idli.tall(tu, tv) - 0.85) * 0.05 + 0.008 * noise(x * 9, y * 9, z * 9);
      return [x * (1 + pit * 0.5), y + pit, z * (1 + pit * 0.5), tu, tv];
    });
    mesh(shape, skin('idli', { roughness: 0.72, bumpScale: 2.4, color: '#f1f6ff', emissive: '#6a6a6c', emissiveIntensity: 0.3 }), g);
    return g;
  },
  dosa() {
    const g = new T.Group(); const long = 6.3; const turns = Math.PI * 2 * 1.42;
    const shape = sheet(130, 120, (u, v) => {
      const a = v * turns - 0.9; const k = u * 2 - 1;
      // crisp, uneven ends and a loose outer flap
      const edge = 0.16 * noise(a * 1.7, k > 0 ? 3 : 8) + 0.06 * noise(a * 6, k > 0 ? 5 : 2);
      const x = k * (long / 2) + edge * Math.pow(Math.abs(k), 8) * Math.sign(k);
      const flap = Math.pow(v, 9) * 0.16;
      let r = 0.5 + 0.1 * (v * turns) / (Math.PI * 2) + flap + 0.05 * Math.pow(Math.abs(k), 4);
      r += 0.022 * noise(x * 1.6, Math.cos(a) * 1.6, Math.sin(a) * 1.6) + 0.02 * (maps.dosa.tall(u, v) - 0.55) + 0.006 * noise(x * 9, a * 6);
      const y = Math.sin(a) * r * 0.78; const z = -Math.cos(a) * r * 1.16;
      return [x, Math.max(y, -0.44 + 0.01 * noise(x * 3, z * 3)) + 0.47 + 0.03 * Math.sin(k * 2.4), z, u, v];
    });
    mesh(shape, skin('dosa', { roughness: 0.42, bumpScale: 3, clearcoat: 0.3, clearcoatRoughness: 0.35, color: '#f4efcf' }), g);
    const inside = skin('dosa', { roughness: 0.7, bumpScale: 1.4, color: '#ffe9c4', side: T.BackSide, emissive: '#5a3b18', emissiveIntensity: 0.25 });
    mesh(shape, inside, g, false);
    return g;
  },
  parotta() {
    const g = new T.Group(); const R = 1.72; const tone = maps.parotta.tall;
    const shape = round(150, 84, (a, v) => {
      const top = v < 0.74; const q = top ? v / 0.74 : 1; const x0 = Math.sin(a); const z0 = Math.cos(a);
      const tu = 0.5 + x0 * 0.485 * q; const tv = 0.5 - z0 * 0.485 * q;
      if (top) {
        const coil = Math.sin(q * 46 - a); // the coiled layers
        const r = R * q * (1 + 0.012 * noise(x0 * 3, z0 * 3, 4) * q);
        const y = 0.34 + 0.05 * (1 - q * q) + 0.03 * coil * smooth(q * 5) + 0.12 * (tone(tu, tv) - 0.6) + 0.045 * noise(x0 * q * 4, z0 * q * 4, 2) - 0.12 * Math.pow(q, 9);
        return [x0 * r, y, z0 * r, tu, tv];
      }
      const d = (v - 0.74) / 0.26; // the side: thin layers on top of each other
      const r = R * (1 + 0.02 * Math.sin(d * 26 + 2 * noise(x0 * 3, z0 * 3, 1)) + 0.02 * Math.sin(d * 3.1) + 0.012 * noise(x0 * 3, z0 * 3, 4)) - 0.35 * Math.pow(d, 7);
      return [x0 * r, mix(0.22, 0, d) + 0.02 * noise(x0 * 5, z0 * 5, d * 4) * (1 - d), z0 * r, 0.5 + x0 * (0.485 - 0.1 * d), 0.5 - z0 * (0.485 - 0.1 * d)];
    });
    const material = skin('parotta', { roughness: 0.46, bumpScale: 3, clearcoat: 0.28, clearcoatRoughness: 0.4, color: '#f2e9cc', side: T.DoubleSide });
    mesh(shape, material, g);
    // loose flaky layers that lift off the top and the rim
    for (let i = 0; i < 15; i += 1) {
      const from = rnd() * 6.3; const span = 0.5 + rnd() * 1.1; const rr = i < 8 ? R * (0.9 + rnd() * 0.12) : R * (0.3 + rnd() * 0.5); const w = 0.07 + rnd() * 0.12; const lift = 0.03 + rnd() * 0.1;
      const strip = sheet(18, 3, (u, v) => {
        const a = from + u * span; const taper = Math.sin(Math.PI * u); const r = rr + (v - 0.3) * w * taper + 0.02 * noise(u * 5, i);
        const y = (i < 8 ? 0.17 + 0.15 * hash(i, 1, 1) : 0.4) + lift * taper * v + 0.015 * noise(u * 7, v * 3, i);
        return [Math.sin(a) * r, y, Math.cos(a) * r, 0.5 + Math.sin(a) * 0.47 * (rr / R), 0.5 - Math.cos(a) * 0.47 * (rr / R)];
      });
      mesh(strip, material, g);
    }
    return g;
  },
  pongal() {
    const g = new T.Group(); const R = 1.85;
    const height = (x, z) => { const q = Math.hypot(x, z) / R; return 0.98 * Math.pow(Math.max(0, 1 - Math.pow(q, 2)), 0.78) + 0.13 * noise(x * 1.5, z * 1.5, 5) * (1 - q * q * 0.7); };
    const rim = (a) => 1 + 0.05 * noise(Math.cos(a) * 1.6, Math.sin(a) * 1.6, 3);
    const shape = round(130, 74, (a, v) => {
      const r = R * v; const x = Math.sin(a) * r * rim(a); const z = Math.cos(a) * r * rim(a);
      const along = v * 0.52 + 0.2 * Math.pow(v, 5); const tu = 0.5 + Math.sin(a) * along; const tv = 0.5 - Math.cos(a) * along; // follows the slope, so the picture does not stretch
      return [x, Math.max(0, height(x, z)) + 0.1 * (maps.pongal.tall(clamp(tu), clamp(tv)) - 0.7) + 0.035 * noise(x * 6, z * 6, 2) * (1 - v * v), z, tu, tv];
    });
    mesh(shape, skin('pongal', { roughness: 0.4, bumpScale: 3, clearcoat: 0.55, clearcoatRoughness: 0.28, color: '#fff3da', emissive: '#6a5220', emissiveIntensity: 0.2 }), g);
    const on = (size, sink, near = 0.95) => { const a = rnd() * 6.283; const r = R * near * Math.sqrt(rnd()); const x = Math.sin(a) * r; const z = Math.cos(a) * r; return [x, height(x, z) - sink, z, size, (rnd() - 0.5) * 0.7 + z * 0.35, rnd() * 6.3, -x * 0.35]; };
    strew('soft', Array.from({ length: small ? 130 : 200 }, () => on(0.26 + rnd() * 0.12, 0.085, 0.95)), g, ['#f2d77c', '#f4de90', '#efd070']);
    strew('ball', Array.from({ length: 26 }, () => on(0.085 + rnd() * 0.03, -0.01)), g);
    strew('cashew', Array.from({ length: 8 }, () => on(0.5, -0.05, 0.72)), g);
    strew('curry', Array.from({ length: 7 }, () => on(0.55, -0.05, 0.75)), g);
    return g;
  },
  lemon() {
    const g = new T.Group(); const R = 2.15;
    const height = (x, z) => { const q = Math.hypot(x, z * 1.12) / R; return 1.22 * Math.pow(Math.max(0, 1 - Math.pow(q, 1.9)), 0.9) + 0.07 * noise(x * 1.5, z * 1.5, 8); };
    const bed = round(70, 30, (a, v) => { const x = Math.sin(a) * R * v; const z = (Math.cos(a) * R * v) / 1.12; return [x, Math.max(0, height(x, z) - 0.05), z, a, v]; });
    const base = mesh(bed, new T.MeshStandardMaterial({ color: '#d9a80c', roughness: 0.7 }), g);
    const on = (size, up, near = 1) => { const a = rnd() * 6.283; const r = R * near * Math.pow(rnd(), 0.5); const x = Math.sin(a) * r; const z = (Math.cos(a) * r) / 1.12; return [x, Math.max(0.02, height(x, z)) + up, z, size, (rnd() - 0.5) * 1.1 + z * 0.3, rnd() * 6.3, -x * 0.3]; };
    const lie = (p) => { p[4] *= 0.3; p[6] = 0; return p; };
    const rain = [
      strew('lemon', Array.from({ length: small ? 2600 : 4600 }, () => on(0.23 + rnd() * 0.07, rnd() * 0.06, 1.03)), g, ['#ffd000', '#ffdc2e', '#f7c200', '#ffe765']),
      strew('nut', Array.from({ length: 34 }, () => on(0.25, 0.07, 0.95)), g, ['#ffffff', '#ffd9b0', '#f2b27c']),
      strew('ball', Array.from({ length: 70 }, () => on(0.06, 0.07)), g),
      strew('curry', Array.from({ length: 11 }, () => lie(on(0.62, 0.08, 0.8))), g),
      strew('chilli', Array.from({ length: 4 }, () => lie(on(0.72, 0.1, 0.7))), g),
    ];
    // Every grain falls on its own: first the ones that end up lowest.
    g.userData.rain = rain.map((m) => { m.frustumCulled = false; const at = m.instanceMatrix.array; return { m, rest: Float32Array.from({ length: m.count }, (_, i) => at[i * 16 + 13]), wait: Float32Array.from({ length: m.count }, (_, i) => clamp(at[i * 16 + 13] / 1.3) * 760 + rnd() * 260) }; });
    g.userData.base = base;
    return g;
  },
  // A photo the kitchen uploaded: a cut-out stands on the leaf, any other is served on a brass plate.
  photo(piece) {
    const g = new T.Group(); const map = new T.Texture(piece.image); map.colorSpace = T.SRGBColorSpace; map.anisotropy = 8; map.needsUpdate = true;
    if (piece.trim) {
      const [x, y, w, h] = piece.trim; map.repeat.set(w, h); map.offset.set(x, 1 - y - h);
      const high = Math.min(2.5, 4.4 / piece.ratio); const geometry = new T.PlaneGeometry(high * piece.ratio, high).translate(0, high / 2, 0);
      const m = mesh(geometry, new T.MeshStandardMaterial({ map, alphaTest: 0.4, side: T.DoubleSide, roughness: 0.6, emissiveMap: map, emissive: '#ffffff', emissiveIntensity: 0.35 }), g);
      m.rotation.x = -0.2; return g;
    }
    const a = piece.image.naturalWidth / piece.image.naturalHeight;
    if (a > 1) { map.repeat.set(1 / a, 1); map.offset.set((1 - 1 / a) / 2, 0); } else { map.repeat.set(1, a); map.offset.set(0, (1 - a) / 2); }
    const R = 1.95; const tilt = new T.Group(); tilt.rotation.x = 0.16; tilt.position.y = 0.34; g.add(tilt);
    const profile = [[0, 0], [1.5, 0], [1.72, 0.1], [1.92, 0.24], [2.04, 0.27], [2.08, 0.24], [1.95, 0.16], [1.74, 0], [1.5, -0.08], [0, -0.08]].map((p) => new T.Vector2(p[0] * (R / 1.95), p[1]));
    mesh(new T.LatheGeometry(profile, 96), brass(), tilt);
    mesh(new T.CircleGeometry(1.66, 64).rotateX(-Math.PI / 2).translate(0, 0.09, 0), new T.MeshPhysicalMaterial({ map, roughness: 0.5, clearcoat: 0.3, emissiveMap: map, emissive: '#ffffff', emissiveIntensity: 0.22 }), tilt);
    return g;
  },
};

// ---------- brass ladle, liquids ----------
let metal;
const brass = () => { metal = metal || new T.MeshPhysicalMaterial({ color: '#d79f3c', metalness: 1, roughness: 0.2, side: T.DoubleSide, envMapIntensity: 1.5 }); return metal; };
function makeLadle(liquid) {
  const g = new T.Group(); const tilt = new T.Group(); g.add(tilt); // turns around the lip, at 0,0,0
  const bowl = new T.Group(); bowl.position.set(0.6, 0, 0); tilt.add(bowl);
  const line = []; for (let i = 0; i <= 14; i += 1) { const a = (i / 14) * Math.PI * 0.5; line.push(new T.Vector2(Math.sin(a) * 0.58, -Math.cos(a) * 0.46)); }
  line.push(new T.Vector2(0.62, 0.02)); for (let i = 14; i >= 0; i -= 1) { const a = (i / 14) * Math.PI * 0.5; line.push(new T.Vector2(Math.sin(a) * 0.54, -Math.cos(a) * 0.42)); }
  mesh(new T.LatheGeometry(line, 48), brass(), bowl);
  const fill = mesh(new T.CircleGeometry(0.53, 40).rotateX(-Math.PI / 2), liquid, bowl, false); fill.position.y = -0.06;
  const path = new T.CatmullRomCurve3([[0.5, -0.06, 0], [0.72, 0.5, -0.05], [0.95, 1.6, -0.15], [1.25, 3.2, -0.3], [1.5, 4.4, -0.42], [1.85, 4.55, -0.5]].map((p) => new T.Vector3(...p)));
  const bar = new T.TubeGeometry(path, 50, 0.07, 10); mesh(bar, brass(), bowl);
  g.userData = { tilt, fill }; g.visible = false;
  return g;
}
function makePool(pool) {
  const kind = LIQUID[pool.of]; const R = pool.r; const A = 72; const B = 26; const group = new T.Group();
  const spin = rnd() * 6; const edge = (a) => 1 + 0.05 * Math.sin(a * 2 + spin) + 0.022 * Math.sin(a * 3 + spin * 2) + 0.008 * Math.sin(a * 5 + spin);
  const geometry = round(A, B, (a, v) => [Math.sin(a) * v, 0, Math.cos(a) * v, 0.5 + Math.sin(a) * v * 0.48, 0.5 - Math.cos(a) * v * 0.48]);
  const material = skin(kind.map, { color: kind.tint, roughness: kind.rough, bumpScale: kind.curl > 0.02 ? 2.4 : 1.4, clearcoat: 1, clearcoatRoughness: kind.rough * 0.5, envMapIntensity: 1.15, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  const surface = mesh(geometry, material, group); surface.frustumCulled = false;
  const wet = new T.MeshPhysicalMaterial({ color: kind.stream, emissive: kind.stream, emissiveIntensity: 0.3, roughness: kind.rough * 0.8, clearcoat: 1, clearcoatRoughness: 0.08, side: T.DoubleSide });
  const ladle = makeLadle(material); group.add(ladle);
  const stream = mesh(round(14, 30, (a, v) => [Math.sin(a), v, Math.cos(a), 0, 0]), wet, group); stream.frustumCulled = false; stream.visible = false;
  // vegetables in the sambar, tempering on the chutney
  const extras = new T.Group(); group.add(extras); const spot = (size, near, up) => { const a = rnd() * 6.283; const r = R * near * Math.sqrt(0.1 + rnd() * 0.9); return [Math.sin(a) * r, up, Math.cos(a) * r, size, (rnd() - 0.5) * 0.5, rnd() * 6.3, 0]; };
  if (pool.of === 'sambar') { strew('stick', [0, 1, 2].map(() => spot(0.42, 0.62, 0.07)), extras); strew('carrot', [0, 1, 2, 3].map(() => spot(0.48, 0.7, 0.08)), extras); }
  strew('ball', Array.from({ length: 12 }, () => spot(0.06, 0.8, kind.thick + 0.0)), extras);
  strew('curry', Array.from({ length: pool.of === 'salna' ? 2 : 3 }, () => spot(0.42, 0.6, kind.thick + 0.03)), extras);
  return { group, surface, ladle, stream, extras, kind, R, A, B, edge, geometry, still: false };
}
// Shape of the pool: how far it has spread (0 to 1), and ripples while it is poured.
function spread(p, grow, ripple, time) {
  const pos = p.geometry.attributes.position; const { A, B, R, kind } = p; const gx = p.group.position.x; const gz = p.group.position.z;
  for (let j = 0; j <= B; j += 1) for (let i = 0; i <= A; i += 1) {
    const v = j / B; const a = (i / A) * Math.PI * 2; const r = R * grow * v * p.edge(a) * (1 - 0.0); const x = Math.sin(a) * r; const z = Math.cos(a) * r;
    const body = Math.pow(1 - Math.pow(v, kind.curl > 0.02 ? 3 : 7), 0.55);
    let y = kind.thick * body * (0.5 + 0.5 * grow);
    if (kind.curl > 0.02) y += kind.curl * Math.sin(v * 13 - a) * body; // swirl of thick chutney
    y += ripple * 0.045 * Math.sin(r * 17 - time / 42) * Math.exp(-r * 1.5) * body;
    pos.setXYZ(j * (A + 1) + i, x, ground(gx + x, gz + z) + y + (v === 1 ? -0.01 : 0.012), z);
  }
  pos.needsUpdate = true; p.geometry.computeVertexNormals(); seam(p.geometry, A, B);
}

// ---------- flying bits: crumbs, flakes, drops ----------
function makeBits(kind, count, parent) {
  const m = new T.InstancedMesh(shapes[kind][0], shapes[kind][1], count); m.instanceMatrix.setUsage(T.DynamicDrawUsage);
  m.castShadow = true; m.receiveShadow = true; m.frustumCulled = false; m.count = 0; parent.add(m);
  m.setColorAt(0, new T.Color('#fff')); // the colour slot has to exist before the shader is made
  return { m, list: [], max: count };
}
const dummy = new T.Object3D(); const tint = new T.Color();
function throwBit(bits, b) { if (bits.list.length >= bits.max) bits.list.shift(); bits.list.push(b); bits.fresh = true; }
function moveBits(bits, dt) {
  const s = Math.min(dt, 40) / 1000; const size = leafSize(); let moved = bits.fresh;
  if (!moved && !bits.list.some((b) => !b.rest)) return false;
  bits.list = bits.list.filter((b) => b.size > 0.004);
  bits.list.forEach((b, i) => {
    if (!b.rest) {
      moved = true;
      b.v[1] -= 15 * s; b.p[0] += b.v[0] * s; b.p[1] += b.v[1] * s; b.p[2] += b.v[2] * s;
      b.r[0] += b.w[0] * s; b.r[1] += b.w[1] * s; b.r[2] += b.w[2] * s;
      const inside = Math.abs(b.p[0]) < size.long / 2 && Math.abs(b.p[2]) < half(b.p[0], size);
      const floor = (inside ? ground(b.p[0], b.p[2], size) : -0.16) + b.size * 0.14;
      if (b.v[1] < 0 && b.p[1] <= floor) {
        b.p[1] = floor; b.hops += 1;
        if (b.drop) { b.rest = true; b.flat = true; } else if (b.hops > 3 || b.v[1] > -0.9) { b.rest = true; if (b.flatten) { b.r[0] = (Math.random() - 0.5) * 0.5; b.r[2] = (Math.random() - 0.5) * 0.5; } }
        else { b.v[1] *= -0.34; b.v[0] *= 0.55; b.v[2] *= 0.55; b.w = b.w.map((w) => w * 0.5); }
      }
    }
    dummy.position.set(...b.p); dummy.rotation.set(...b.r); dummy.scale.set(b.size, b.flat ? b.size * 0.3 : b.size, b.size); dummy.updateMatrix(); bits.m.setMatrixAt(i, dummy.matrix); bits.m.setColorAt(i, tint.set(b.colour));
  });
  bits.m.count = bits.list.length; bits.m.instanceMatrix.needsUpdate = true; if (bits.m.instanceColor) bits.m.instanceColor.needsUpdate = true; bits.fresh = false;
  return moved;
}
function scatter(it, x, y, z, radius, strength) {
  const b = it.plan.bits; if (!b) return;
  for (let i = 0; i < b.count * strength; i += 1) {
    const a = Math.random() * 6.283; const out0 = radius * (0.55 + Math.random() * 0.5); const push = 0.8 + Math.random() * 2.6;
    throwBit(it.bits, { p: [x + Math.sin(a) * out0 * it.wide, y + 0.25 + Math.random() * 0.3, z + Math.cos(a) * out0 * 0.5], v: [Math.sin(a) * push * it.wide * 0.8, 2 + Math.random() * 4.2, Math.cos(a) * push * 0.8], r: [Math.random() * 6, Math.random() * 6, Math.random() * 6], w: [0, 0, 0].map(() => (Math.random() - 0.5) * 22), size: b.size * (0.45 + Math.random() * 1.1), colour: b.colour[Math.floor(Math.random() * b.colour.length)], hops: 0, flatten: b.kind !== 'grain' });
  }
}

// A soft dark spot where food touches the leaf.
let spotMap;
function touch(make) {
  if (!spotMap) {
    const c = document.createElement('canvas'); c.width = c.height = 128; const pen = c.getContext('2d'); const g = pen.createRadialGradient(64, 64, 20, 64, 64, 64);
    g.addColorStop(0, 'rgba(6,20,2,0.95)'); g.addColorStop(0.62, 'rgba(6,20,2,0.7)'); g.addColorStop(1, 'rgba(6,20,2,0)'); pen.fillStyle = g; pen.fillRect(0, 0, 128, 128); spotMap = new T.CanvasTexture(c);
  }
  const [w, d] = { idli: [2.7, 2.7], dosa: [6.9, 1.9], parotta: [4.2, 4.2], pongal: [4.5, 4.5], lemon: [5, 4.6], photo: [3.6, 2] }[make];
  const m = new T.Mesh(sheet(24, 24, (u, v) => [(u - 0.5) * w, 0, (v - 0.5) * d, u, v]), new T.MeshBasicMaterial({ map: spotMap, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }));
  m.userData.size = [w, d]; m.renderOrder = 1; return m;
}

// ---------- one dish ----------
function planFor(known, kind, shape, src, image) {
  if (SERVE[known]) return SERVE[known];
  const like = SERVE[kind] || SERVE.idli;
  return { pieces: [{ make: 'photo', at: [0, 0.35], tall: [0, 0.1], turn: 0, image, trim: shape.trim, ratio: shape.ratio }], pools: [], bits: like.bits };
}
function build(layer, plan) {
  const group = new T.Group(); group.visible = false; scene.add(group);
  const it = { plan, group, clock: -1, hit: [], wide: plan.pieces[0].make === 'dosa' ? 2.6 : 1, images: [] };
  seed = 11 + plan.pieces.length * 31 + plan.pools.length * 7;
  const made = {};
  it.pieces = plan.pieces.map((piece) => {
    const holder = new T.Group(); const below = touch(piece.make); group.add(below); const body = made[piece.make] ? made[piece.make].clone() : food[piece.make](piece); made[piece.make] = body;
    body.rotation.y = piece.turn; holder.add(body); group.add(holder); return { holder, body, below };
  });
  it.pools = plan.pools.map((pool) => { const p = makePool(pool); group.add(p.group); return p; });
  it.bits = makeBits(plan.bits.kind, 240, group); it.drops = makeBits('crumb', 60, group);
  arrange(it);
  renderer.compile(scene, camera);
  return it;
}
function arrange(it) {
  it.phone = phone;
  it.plan.pieces.forEach((piece, i) => { const [x, z] = phone ? piece.tall : piece.at; const s = phone ? piece.small || 0.94 : 1; it.pieces[i].spot = [x, ground(x, z) + (piece.up || 0) * s + 0.015, z, s]; it.pieces[i].holder.scale.setScalar(s);
    const { below } = it.pieces[i]; const pos = below.geometry.attributes.position; below.visible = !piece.up; below.position.set(x, 0.012, z); below.scale.set(s, 1, s);
    for (let k = 0; k < pos.count; k += 1) pos.setY(k, ground(x + pos.getX(k) * s, z + pos.getZ(k) * s)); pos.needsUpdate = true; });
  it.plan.pools.forEach((pool, i) => { const p = it.pools[i]; const [x, z] = phone ? pool.tall : pool.at; p.group.position.set(x, 0, z); p.R = pool.r * (phone ? 0.8 : 1); p.extras.scale.setScalar(phone ? 0.8 : 1); p.extras.position.y = ground(x, z); p.still = false; });
  it.bits.list = []; it.drops.list = []; it.bits.fresh = it.drops.fresh = true; it.clock = -1;
}
const landing = (piece) => (piece.after || 0) + FALL;
const lastLanding = (plan) => (plan.rain ? 1150 : Math.max(...plan.pieces.map(landing)));
const pourStart = (plan, i) => lastLanding(plan) + 260 + i * NEXT;
const length = (plan) => pourStart(plan, Math.max(0, plan.pools.length - 1)) + POUR + 900;

function pour(it, i, t, now) {
  const p = it.pools[i]; const { kind, ladle, stream } = p; const { tilt, fill } = ladle.userData;
  const wet = clamp((t - 430) / (POUR - 260));
  p.surface.visible = p.extras.visible = wet > 0;
  if (wet <= 0) p.still = false;
  else if (!p.still) {
    const calm = 1 - smooth((t - POUR) / 800);
    spread(p, 0.14 + 0.86 * out(wet), t > 1e5 ? 0 : calm, now); p.still = t > POUR + 850;
    const up = smooth((wet - 0.25) / 0.6); p.extras.scale.setScalar((phone ? 0.8 : 1) * (0.3 + 0.7 * up)); p.extras.position.y = ground(p.group.position.x, p.group.position.z) - 0.16 * (1 - up);
  }
  // The ladle swings in, tips, and leaves.
  const come = smooth(t / 420); const go = smooth((t - POUR - 100) / 480); const away = (1 - come) + go;
  ladle.visible = t > 0 && go < 1;
  const gy = ground(p.group.position.x, p.group.position.z);
  if (ladle.visible) {
    ladle.position.set(away * 2.6, gy + LIP + away * 4.2, -away * 0.9);
    tilt.rotation.z = mix(-0.12, 0.72, smooth((t - 220) / 330) * (1 - smooth((t - POUR + 60) / 260)));
    ladle.rotation.y = 0.35 + away * 0.5; fill.scale.setScalar(1 - 0.3 * smooth(wet)); fill.position.y = -0.06 - 0.16 * wet;
  }
  const head = Math.pow(clamp((t - 340) / 190), 1.7); const tail = Math.pow(clamp((t - POUR - 20) / 260), 1.7);
  stream.visible = head > 0 && tail < 1;
  if (stream.visible) {
    const pos = stream.geometry.attributes.position; const y1 = gy + LIP; const y0 = gy + kind.thick * 0.7;
    for (let j = 0; j <= 30; j += 1) for (let k = 0; k <= 14; k += 1) {
      const d = mix(tail, head, j / 30); const a = (k / 14) * Math.PI * 2; const end = j === 0 && tail > 0 ? 0.2 : j === 30 && head < 1 ? 0.25 : 1;
      let r = kind.width * (1.25 - 0.6 * Math.sqrt(d)) * (1 + 0.13 * Math.sin(d * 15 - now / 38)) * end; if (d > 0.93) r *= 1 + (d - 0.93) * 14;
      pos.setXYZ(j * 15 + k, Math.sin(a) * r + 0.02 * Math.sin(now / 95 + d * 5) * d, mix(y1, y0, d), Math.cos(a) * r * 0.8);
    }
    pos.needsUpdate = true; stream.geometry.computeVertexNormals();
    if (head >= 1 && t < POUR && Math.random() < 0.3) { const a = Math.random() * 6.3; throwBit(it.drops, { p: [p.group.position.x, gy + 0.15, p.group.position.z], v: [Math.sin(a) * 1.5, 1.5 + Math.random() * 1.8, Math.cos(a) * 1.5], r: [0, 0, 0], w: [0, 0, 0], size: 0.03 + Math.random() * 0.06, colour: kind.stream, hops: 0, drop: true }); }
  }
  return t > 0 && t < POUR + 900;
}

// Moves everything to the moment t (milliseconds). Returns how hard the table shakes.
function show(it, t, pen, dt, now = 0) {
  if (it.phone !== phone) arrange(it);
  if (t < it.clock) { it.hit = []; it.bits.list = []; it.drops.list = []; it.bits.fresh = it.drops.fresh = true; }
  const first = t !== it.clock && (it.clock < 0 || t > 1e5);
  let shake = 0; let moving = first; it.clock = t;
  it.plan.pieces.forEach((piece, i) => {
    const { holder, body, spot } = it.pieces[i]; const start = piece.after || 0;
    if (it.plan.rain) { moving = rain(it, body, t, spot, holder) || moving; if (pen && t > 560 && t < 900 && !it.hit[i]) { it.hit[i] = true; scatter(it, spot[0], 0.1, spot[2], 2, 1); wave.value.set(spot[0], spot[2], 0.5, 0); it.waveAt = now; } return; }
    const since = t - landing(piece); const fall = clamp((t - start) / FALL); holder.visible = t >= start;
    if (since < 1200) moving = true;
    let y = HIGH * (1 - fall * fall); let sx = 1; let sy = 1; const k = 1 - fall; const way = i % 2 ? -1 : 1; let lean = 0;
    if (since >= 0) {
      const soft = piece.make === 'pongal' ? 1.5 : piece.make === 'dosa' ? 0.5 : 1;
      const squash = 0.16 * soft * Math.exp(-since / 130) * Math.cos(since / 58);
      y = Math.abs(Math.sin((since / 270) * Math.PI)) * 0.34 * Math.exp(-since / 170) / soft; sy = 1 - squash; sx = 1 + squash * 0.5;
      lean = way * 0.09 * Math.exp(-since / 190) * Math.sin(since / 70);
      if (since < 1000) shake += Math.exp(-since / 170) * Math.cos(since / 40);
      it.plan.pieces.slice(i + 1).forEach((other) => { const s = t - landing(other); if (s > 0 && s < 800) sy -= 0.09 * Math.exp(-s / 120) * Math.cos(s / 54); });
      if (pen && !it.hit[i]) { it.hit[i] = true; if (since < 400) { scatter(it, spot[0], spot[1], spot[2], it.wide > 1 ? 1.1 : 1.5, i ? 0.7 : 1); wave.value.set(spot[0], spot[2], 1, 0); it.waveAt = now; } }
    }
    it.pieces[i].below.material.opacity = Math.pow(fall, 4) * (since > 0 ? 1 - Math.min(0.6, y) : 1);
    holder.position.set(spot[0], spot[1] + y, spot[2]); holder.scale.set(spot[3] * sx, spot[3] * sy, spot[3] * sx);
    holder.rotation.set(k * 1.1 * way, k * 1.6, lean + k * 0.5 * way);
  });
  wave.value.w = it.waveAt && t < 1e5 ? (now - it.waveAt) / 1000 : 9; if (wave.value.w < 1.2) moving = true;
  it.plan.pools.forEach((_, i) => { moving = pour(it, i, t - pourStart(it.plan, i), now) || moving; });
  if (pen) { moving = moveBits(it.bits, dt) || moving; moving = moveBits(it.drops, dt) || moving; }
  else { it.bits.m.count = it.bits.list.length; it.drops.m.count = it.drops.list.length; }
  if (it === current) { if (moving) renderer.shadowMap.needsUpdate = true; draw(it, t, dt || 16, now); }
  return clamp(shake, -1, 1);
}
function rain(it, g, t, spot, holder) {
  holder.visible = t > 0; holder.position.set(spot[0], spot[1], spot[2]); holder.scale.setScalar(spot[3]);
  const k = smooth((t - 250) / 800); it.pieces[0].below.material.opacity = k; g.userData.base.scale.set(0.5 + 0.5 * k, Math.max(0.01, k), 0.5 + 0.5 * k);
  if (it.settled && t > 1700) return false; it.settled = t > 1700;
  g.userData.rain.forEach(({ m, rest, wait }) => {
    const at = m.instanceMatrix.array;
    for (let i = 0; i < m.count; i += 1) {
      const f = (t - wait[i]) / 480; const over = t - wait[i] - 480;
      at[i * 16 + 13] = f < 0 ? 30 : rest[i] + (f < 1 ? 8 * (1 - f * f) : Math.abs(Math.sin(over / 75)) * 0.2 * Math.exp(-over / 90));
    }
    m.instanceMatrix.needsUpdate = true;
  });
  return true;
}

// ---------- camera ----------
const REST = { wide: { up: 0.5, far: 17 }, tall: { up: 0.72, far: 17 } };
const TARGET = new T.Vector3(0, 0.35, 0);
const look = { turn: 0, up: 0, near: 0, started: 0 };
function aimCamera(turn, up, far) {
  camera.position.set(TARGET.x + Math.sin(turn) * Math.cos(up) * far, TARGET.y + Math.sin(up) * far, TARGET.z + Math.cos(turn) * Math.cos(up) * far);
  camera.lookAt(TARGET); camera.updateMatrixWorld();
}
const BACK = { parotta: 1.55, idli: 0.8, pongal: 0.6, lemon: 0.7 }; // how far behind its centre a dish is still that tall
const TALL = { idli: 0.75, dosa: 1.15, parotta: 1.2, pongal: 1.25, lemon: 1.35, photo: 1.2 };
// The size of the picture at rest: left, right, top and bottom for a camera at distance 1.
function frame(plan) {
  const rest = REST[phone ? 'tall' : 'wide']; aimCamera(0, rest.up, rest.far);
  const size = leafSize(); const points = [];
  for (let i = 0; i <= 12; i += 1) { const x = (i / 12 - 0.5) * size.long; const w = half(x, size); points.push([x, ground(x, w, size), w], [x, ground(x, w, size), -w]); }
  let low = 9; let high = -9; let left = 9; let right = -9; const v = new T.Vector3();
  const see = (p) => { v.set(...p).applyMatrix4(camera.matrixWorldInverse); return [v.x / -v.z, v.y / -v.z]; };
  points.forEach((p) => { const [x, y] = see(p); left = Math.min(left, x); right = Math.max(right, x); low = Math.min(low, y); high = Math.max(high, y); });
  plan.pieces.forEach((piece) => { const [x, z] = phone ? piece.tall : piece.at; high = Math.max(high, see([x, piece.trim ? Math.min(2.5, 4.4 / piece.ratio) : TALL[piece.make], z - (piece.make === 'photo' && !piece.trim ? 1.9 : BACK[piece.make] || 0.3)])[1]); });
  return { left, right, low, high };
}
function outline(plan, isPhone) { phone = isPhone; const f = frame(plan); return { top: 0, ratio: (f.right - f.left) / (f.high - f.low) }; }
const fit = () => 1.06;
// left, top, wide: where the picture of leaf and food belongs on the stage, in pixels.
function place(it, left, top, wide) {
  const f = frame(it.plan); const s = wide / (f.right - f.left);
  it.view = { s, cx: left - f.left * s, cy: top + f.high * s }; it.left = left; it.top = top; it.L = wide;
  it.at = (x) => x * wide;
  const main = it.plan.pieces[it.plan.pieces.length - 1]; const [x, z] = phone ? main.tall : main.at;
  const v = new T.Vector3(x, TALL[main.make] * 0.8, z).applyMatrix4(camera.matrixWorldInverse);
  it.steam = [it.view.cx + (v.x / -v.z) * s, it.view.cy - (v.y / -v.z) * s, wide * (phone ? 1 : 0.7)];
}
function size(w, h) {
  if (w === W && h === H) return; W = w; H = h; phone = w <= 820; renderer.setPixelRatio(dpr); renderer.setSize(w, h, false); renderer.shadowMap.needsUpdate = true;
}
function start(it, now) { // a dish comes on stage
  if (current) current.group.visible = false;
  current = it; it.group.visible = true; look.started = now; slow.n = 0; renderer.shadowMap.needsUpdate = true;
}
const slow = { n: 0, sum: 0 };
function draw(it, t, dt, now) {
  const rest = REST[phone ? 'tall' : 'wide']; const since = now - look.started; const calm = t > 1e5;
  // It starts low and close at the side, swings round while the food lands, then drifts.
  const come = calm ? 0 : Math.pow(1 - clamp(since / 2600), 3); const pouring = calm ? 0 : smooth((t - lastLanding(it.plan)) / 900) * (1 - smooth((t - length(it.plan) + 300) / 1400));
  const ease = 1 - Math.exp(-dt / 220);
  look.turn += (aim.x * 0.5 - look.turn) * ease; look.up += (aim.y * 0.22 - look.up) * ease;
  const drift = calm ? 0 : Math.sin(since / 3400) * 0.11 * (1 - come);
  aimCamera(-0.62 * come + drift + look.turn + 0.1 * pouring * (it.plan.pools.length ? 1 : 0), clamp(rest.up - 0.2 * come + look.up + 0.07 * pouring, 0.16, 1.1), rest.far * (1 - 0.16 * come - 0.045 * pouring));
  const { s, cx, cy } = it.view; const near = 2; const farEnd = 60;
  camera.projectionMatrix.set((2 * s) / W, 0, 1 - (2 * cx) / W, 0, 0, (2 * s) / H, (2 * cy) / H - 1, 0, 0, 0, -(farEnd + near) / (farEnd - near), (-2 * farEnd * near) / (farEnd - near), 0, 0, -1, 0);
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  const lamp = calm ? 1 : 0.25 + 0.75 * smooth((since - 150) / 900); key.intensity = 3.5 * lamp; rim.intensity = 1.7 * lamp; scene.environmentIntensity = 0.28 + 0.2 * lamp;
  const size0 = phone ? 'tall' : 'wide'; leaves.wide.visible = size0 === 'wide'; leaves.tall.visible = size0 === 'tall';
  // Keeps the movement smooth: a slow device gets fewer pixels.
  if (!calm && dt < 60) { slow.n += 1; slow.sum += dt; if (slow.n === 40) { if (slow.sum / 40 > 21 && dpr > 0.8) { dpr = Math.max(0.8, dpr * 0.82); renderer.setPixelRatio(dpr); } slow.n = 0; slow.sum = 0; } }
  renderer.render(scene, camera);
}
// A still picture of the stage, for the scene that is being wiped away.
function snapshot() {
  const copy = document.createElement('canvas'); copy.width = canvas.width; copy.height = canvas.height; copy.className = 'mf-3d';
  if (current) { renderer.render(scene, camera); copy.getContext('2d').drawImage(canvas, 0, 0); }
  return copy;
}

// ---------- studio ----------
function studio() {
  const room = new T.Scene(); room.background = new T.Color('#1b1510');
  const panel = (colour, power, w, h, at) => { const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(colour).multiplyScalar(power), side: T.DoubleSide })); m.position.set(...at); m.lookAt(0, 0, 0); room.add(m); };
  panel('#ffe7c2', 9, 7, 5, [-6, 7, 3]); panel('#fff4e0', 5, 9, 2, [2, 9, -5]); panel('#ffd39a', 5, 2, 8, [9, 3, -3]); panel('#dfe9ff', 2.2, 6, 3, [6, 4, 8]); panel('#9a6a35', 0.8, 30, 30, [0, -8, 0]);
  const maker = new T.PMREMGenerator(renderer); scene.environment = maker.fromScene(room, 0.035).texture; maker.dispose();
  key = new T.DirectionalLight('#fff0d6', 2.7); key.position.set(-6.5, 7.6, 1.6); key.castShadow = true;
  const shadow = key.shadow; shadow.mapSize.set(small ? 1024 : 2048, small ? 1024 : 2048); Object.assign(shadow.camera, { left: -6.5, right: 6.5, top: 5.5, bottom: -5.5, near: 1, far: 22 }); shadow.bias = -0.0006; shadow.normalBias = 0.025; shadow.radius = 5;
  rim = new T.DirectionalLight('#ffcf8c', 2.2); rim.position.set(5, 4, -7); scene.add(key, rim);
  table = new T.Mesh(new T.PlaneGeometry(40, 24).rotateX(-Math.PI / 2), new T.ShadowMaterial({ opacity: 0.5 })); table.position.y = -0.17; table.receiveShadow = true; scene.add(table);
}
const refresh = () => { renderer.shadowMap.needsUpdate = true; };
async function init() {
  canvas = document.createElement('canvas'); canvas.className = 'mf-3d';
  small = Math.min(window.innerWidth, window.innerHeight) < 600;
  const gl = canvas.getContext('webgl2', { alpha: true, antialias: true, powerPreference: 'high-performance' });
  if (!gl) throw new Error('No WebGL');
  renderer = new T.WebGLRenderer({ canvas, context: gl, alpha: true, antialias: true });
  renderer.toneMapping = T.NeutralToneMapping; renderer.toneMappingExposure = 1.12; renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFShadowMap; renderer.shadowMap.autoUpdate = false;
  dpr = Math.min(window.devicePixelRatio || 1, small ? 1.75 : 2);
  scene = new T.Scene(); camera = new T.PerspectiveCamera(); camera.matrixAutoUpdate = true;
  await Promise.all(['leaf', 'dosa', 'idli', 'parotta', 'pongal', 'sambar', 'coconut', 'tomato'].map(load));
  studio(); garnish(); leaves = { wide: makeLeaf(LEAF.wide), tall: makeLeaf(LEAF.tall) }; scene.add(leaves.wide, leaves.tall);
  Object.values(maps).forEach(({ map, bump }) => { renderer.initTexture(map); renderer.initTexture(bump); });
  canvas.addEventListener('webglcontextlost', (event) => event.preventDefault());
  canvas.addEventListener('webglcontextrestored', refresh);
  return window.menu3d;
}
window.menu3d = { real: true, init, planFor, outline, fit, build, place, show, length, lastLanding, size, start, snapshot, refresh, aim, preload() {}, thumbs: {}, get canvas() { return canvas; }, get pixels() { return dpr; } };
