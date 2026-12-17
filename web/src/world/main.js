// The playable town: a tabletop film set at dusk, four heroes made from four sentences.
// Walk with the arrows / WASD or a thumb, press E (or tap) next to another hero to play it,
// Space to act: each hero's action is its own, and it lights the paper lanterns on the ground.
//
// Test parameters (used for the headless screenshots and films):
//   ?shot=1          no intro, no fade, every hero loaded before the first frame
//   &hero=<slug>     who you play           &x=<n>&z=<n>  where they stand
//   &dir=<view>      side, left, front, back
//   &walk=<x>,<z>    keep walking that way  &act=<seconds> trigger the action at that time
//   &freeze=<seconds> stop the clock there  &lit=1        every lantern already lit
//   &manual=1        no loop: the test script calls __world.step(dt) itself (to film it)
//   &q=low           the phone settings

import * as THREE from 'three';
import { PIECES, STRINGS, SPAWNS, FIRST, BOUNDS, LIGHT_RECT, TINT } from './layout.js';
import * as S from './shaders.js';
import { Post } from './post.js';
import { Sound } from './audio.js';

const Q = new URLSearchParams(location.search);
const SHOT = Q.has('shot');
const MANUAL = Q.has('manual');
const TOUCH = matchMedia('(pointer: coarse)').matches || Q.get('q') === 'low';
const $ = (id) => document.getElementById(id);
const rnd = (a, b) => a + Math.random() * (b - a);
document.body.classList.toggle('touch', TOUCH);
if (SHOT) document.body.classList.add('in'); // a still: the interface is simply there

function fail(e, text = 'The town could not be loaded. Reload the page to try again.') {
  const l = $('loader');
  if (l && !l.classList.contains('off')) l.querySelector('span').textContent = text;
  if (e) console.error(e.reason || e.error || e);
}
addEventListener('error', fail);
addEventListener('unhandledrejection', fail);

// ---------------------------------------------------------------- renderer

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance', preserveDrawingBuffer: SHOT || MANUAL });
} catch (e) {
  fail(e, 'This page needs WebGL 2, which this browser does not offer.');
  throw e;
}
renderer.autoClear = false;
document.body.prepend(renderer.domElement);
const canvas = renderer.domElement;
canvas.addEventListener('webglcontextlost', (e) => e.preventDefault());
canvas.addEventListener('webglcontextrestored', () => location.reload());
let pixelRatio = Math.min(devicePixelRatio || 1, TOUCH ? 1.75 : 2);
const post = new Post(renderer, { taps: TOUCH ? 10 : 18 });
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(36, 1, 1, 90);
const sound = new Sound();

// Uniforms every material shares.
const U = {
  uLight: { value: null },
  uLightRect: { value: new THREE.Vector4(LIGHT_RECT.x0, LIGHT_RECT.z0, 1 / LIGHT_RECT.w, 1 / LIGHT_RECT.d) },
  uAmbient: { value: new THREE.Color(0.15, 0.19, 0.4) },
  uWarm: { value: new THREE.Color(1.0, 0.5, 0.18) },
  uFog: { value: new THREE.Color(0.075, 0.08, 0.2) },
  uFogRange: { value: new THREE.Vector2(13, 34) },
  uTime: { value: 0 },
  uFlicker: { value: 1 },
  uPulsePos: { value: new THREE.Vector3(0, -50, 0) },
  uPulse: { value: new THREE.Vector4(1, 1, 1, 0) },
  uNear: { value: new THREE.Vector2(1.6, 4.2) },
  uHole: { value: new THREE.Vector4(0, 0, 1, 1) },
};

// ---------------------------------------------------------------- loading

const loader = new THREE.TextureLoader();
let loaded = 0, toLoad = 0;
function texture(url, { atlas = false, repeat = false } = {}) {
  toLoad++;
  return loader.loadAsync(url).then((t) => {
    t.colorSpace = THREE.SRGBColorSpace;
    t.premultiplyAlpha = !repeat;
    if (atlas) { t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; }
    if (repeat) { t.wrapS = t.wrapT = THREE.MirroredRepeatWrapping; t.anisotropy = 4; }
    t.needsUpdate = true;
    renderer.initTexture(t); // sent to the graphics card now, not at the first turn of a hero
    const bar = $('loader')?.querySelector('i');
    if (bar) bar.style.width = `${(100 * ++loaded) / toLoad}%`;
    return t;
  });
}
const VIEWS = ['side', 'front', 'back'];
// A hero's pictures: a walk for each view, and a run for the views that have one.
const heroTextures = (h) => Promise.all([
  ...VIEWS.map((v) => texture(`/world/${h.views[v].image}`, { atlas: true })),
  ...VIEWS.map((v) => (h.views[v].run ? texture(`/world/${h.views[v].run.image}`, { atlas: true }) : null)),
]).then((t) => ({ side: t[0], front: t[1], back: t[2], run: { side: t[3], front: t[4], back: t[5] } }));

const world = await (await fetch('/world/world.json')).json();
// The Christmas tree is part of the set in season only; ?xmas=1 or ?xmas=0 decides whatever the date.
const today = new Date(), FESTIVE = Q.has('xmas') ? Q.get('xmas') !== '0' : today.getMonth() === 11 || (today.getMonth() === 0 && today.getDate() <= 6);
const SET = PIECES.filter((p) => !p.festive || FESTIVE);
const pieceNames = [...new Set(SET.map((p) => p.p)), 'lantern', 'cloud', 'seagull', 'pumpkin', 'loaf'];
const firstData = world.heroes.find((h) => h.slug === (Q.get('hero') || FIRST)) || world.heroes[0];
// The set and the first hero are enough to start; the three others arrive behind.
const [groundTex, pieceTex, firstTex] = await Promise.all([
  texture(`/world/${world.ground}`, { repeat: true }),
  Promise.all(pieceNames.map((n) => texture(`/world/${world.pieces[n].image}`))).then((list) => Object.fromEntries(list.map((t, i) => [pieceNames[i], t]))),
  heroTextures(firstData),
]);

// ---------------------------------------------------------------- materials

const quad = new THREE.PlaneGeometry(1, 1).translate(0, 0.5, 0); // base line at the bottom
const centred = new THREE.PlaneGeometry(1, 1);
const FULL = new THREE.Vector4(0, 0, 1, 1);

function spriteMaterial(map, { glow = 0, side = 0, dim = 1, anchor = [0.5, 1] } = {}) {
  return new THREE.ShaderMaterial({
    vertexShader: S.spriteVert, fragmentShader: S.spriteFrag, transparent: true, premultipliedAlpha: true, side: THREE.DoubleSide,
    uniforms: {
      ...U, map: { value: map }, uFrame: { value: FULL.clone() }, uAnchor: { value: new THREE.Vector2(...anchor) },
      uSway: { value: 0 }, uPull: { value: 0 }, uGlow: { value: glow }, uSide: { value: side }, uDim: { value: dim }, uOpacity: { value: 1 }, uHoleK: { value: 0 },
    },
  });
}
// A paper lantern is its picture lit from inside, as much as uGlow says (0 = not lit yet: pale paper).
const lanternFrag = S.spriteFrag.replace('lit = mix(lit * uDim, uFog', 'lit = mix(mix(vec3(dot(lit, vec3(0.4))) * vec3(1.0, 0.96, 0.88), lit, 0.15), c * vec3(1.05, 0.62, 0.3) * (1.0 + 0.08 * sin(uTime * 1.7 + vWorld.x * 4.0)), clamp(uGlow, 0.0, 1.0));\n  lit = mix(lit * uDim, uFog');
function lanternMaterial(anchor) {
  const m = spriteMaterial(pieceTex.lantern, { anchor, glow: 1 });
  m.fragmentShader = lanternFrag;
  return m;
}
function shadowMesh(source) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(12), 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 1]), 2));
  geo.setIndex([0, 1, 2, 0, 2, 3]);
  const mat = new THREE.ShaderMaterial({
    vertexShader: S.shadowVert, fragmentShader: S.shadowFrag, transparent: true, premultipliedAlpha: true, depthWrite: false, side: THREE.DoubleSide,
    uniforms: { map: source.map, uFrame: source.uFrame, uFlip: { value: 0 }, uStrength: { value: 0.4 } },
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = 2;
  return mesh;
}
// Lay a picture on the ground from its base (x, z), `left` and `right` of the base point,
// `h` long, in the direction (dx, dz).
function layShadow(mesh, x, z, left, right, h, dx, dz) {
  const p = mesh.geometry.attributes.position, px = -dz, pz = dx, y = 0.02;
  p.setXYZ(0, x - px * left, y, z - pz * left);
  p.setXYZ(1, x + px * right, y, z + pz * right);
  p.setXYZ(2, x + px * right + dx * h, y, z + pz * right + dz * h);
  p.setXYZ(3, x - px * left + dx * h, y, z - pz * left + dz * h);
  p.needsUpdate = true;
}
function halo(color, size, power, flat = false) {
  const mesh = new THREE.Mesh(centred, new THREE.ShaderMaterial({
    vertexShader: flat ? S.haloFlatVert : S.haloVert, fragmentShader: S.haloFrag, transparent: true, premultipliedAlpha: true, depthWrite: false,
    uniforms: { uColor: { value: new THREE.Color(...color) }, uPower: { value: power }, uFogRange: U.uFogRange },
  }));
  mesh.scale.set(size, size, 1);
  mesh.userData.power = power;
  return mesh;
}
const blobMaterial = () => new THREE.ShaderMaterial({
  vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: 'varying vec2 vUv; void main(){ float k = pow(max(0.0, 1.0 - length(vUv - 0.5) * 2.0), 1.3) * 0.7; gl_FragColor = vec4(0.0, 0.0, 0.0, k); }',
  transparent: true, premultipliedAlpha: true, depthWrite: false,
});
// The line of shade where something round and heavy meets the ground. Its picture shows it a
// little from above, so its bottom edge is an arc, and a shadow laid on the ground starts from
// the straight base line behind that arc: nothing dark touched the edge, and the thing floated
// (the fountain, on snow). This is the picture's own outline, blurred and let down a little, in
// the picture's plane, drawn just before it: it follows the arc from wherever the camera looks.
// (Tried first: an ellipse on the ground. It slid out on one side as the camera moved.)
const footMaterial = (map, w, h, top) => new THREE.ShaderMaterial({
  vertexShader: `varying vec2 vUv; void main(){ vUv = (uv - 0.5) * ${(1 + 2 * FOOT_ROOM).toFixed(3)} + 0.5; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `uniform sampler2D map; uniform vec2 uBlur; uniform float uDrop; uniform float uTop; varying vec2 vUv;
    float cover(vec2 p){ return texture2D(map, p).a * step(0.0, p.x) * step(p.x, 1.0) * step(0.0, p.y) * step(p.y, 1.0); }
    void main(){
      vec2 p = vUv + vec2(0.0, uDrop);
      float a = cover(p) * 2.0;
      for (int i = 0; i < 12; i++) { float t = float(i) * 0.5236; vec2 d = vec2(cos(t), sin(t)) * uBlur; a += cover(p + d) + cover(p + d * 0.5); }
      float k = smoothstep(0.08, 0.8, a / 26.0) * 0.68 * (1.0 - smoothstep(uTop * 0.55, uTop, vUv.y));
      gl_FragColor = vec4(0.0, 0.0, 0.0, k);
    }`,
  uniforms: { map: { value: map }, uBlur: { value: new THREE.Vector2(FOOT_BLUR / w, FOOT_BLUR / h) }, uDrop: { value: FOOT_DROP / h }, uTop: { value: top } },
  transparent: true, premultipliedAlpha: true, depthWrite: false, depthTest: false,
});
const flat = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
const order = (z) => 100 + z; // back to front: everything upright is drawn in the order of its base line

// ---------------------------------------------------------------- sky and ground

const sky = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
  vertexShader: S.skyVert, fragmentShader: S.skyFrag, depthTest: false, depthWrite: false,
  uniforms: { uHorizon: { value: 0 }, uPerRad: { value: 1 }, uPan: { value: 0 }, uAspect: { value: 1 }, uTime: U.uTime, uFog: U.uFog },
}));
sky.frustumCulled = false; sky.renderOrder = -10;
scene.add(sky);

const groundUniforms = {
  ...U, map: { value: groundTex }, uRing: { value: new THREE.Vector4(0, 0, 0, 0) },
  uSquare: { value: new THREE.Vector4(0, 0.1, 9.4, 5.6) }, uSnow: { value: FESTIVE ? 1 : 0 },
};
const ground = new THREE.Mesh(new THREE.PlaneGeometry(140, 110).rotateX(-Math.PI / 2).translate(0, 0, -25), new THREE.ShaderMaterial({ vertexShader: S.groundVert, fragmentShader: S.groundFrag, uniforms: groundUniforms }));
ground.renderOrder = 0;
scene.add(ground);

// Footprints, in season: every foot that lands presses one into the snow (the shader shows it
// only where snow lies). One instanced mesh; the oldest print is the next one pressed.
const treads = FESTIVE ? (() => {
  const N = 320, place = new Float32Array(N * 4).fill(-1e4);
  const geo = new THREE.InstancedBufferGeometry().copy(flat);
  const attr = new THREE.InstancedBufferAttribute(place, 4);
  attr.setUsage(THREE.DynamicDrawUsage);
  geo.setAttribute('aPlace', attr);
  geo.instanceCount = N;
  const mesh = new THREE.Mesh(geo, new THREE.ShaderMaterial({
    vertexShader: S.treadVert, fragmentShader: S.treadFrag, transparent: true, depthWrite: false,
    blending: THREE.CustomBlending, blendSrc: THREE.DstColorFactor, blendDst: THREE.ZeroFactor, // what is there, times the print
    uniforms: { ...U, uSquare: groundUniforms.uSquare, uSnow: groundUniforms.uSnow, uSize: { value: new THREE.Vector2(0.13, 0.23) }, uLife: { value: 24 } },
  }));
  mesh.frustumCulled = false; mesh.renderOrder = 0.5;
  scene.add(mesh);
  let next = 0;
  return { n: 0, press(x, z, heading) { place.set([x, z, heading, clock], next * 4); next = (next + 1) % N; attr.needsUpdate = true; this.n++; } };
})() : null;

// ---------------------------------------------------------------- the set

const heroes = [];
let player = null;
const lights = [];     // { x, z, r, i, level } warm pools on the ground
const occluders = [];  // { x, z, rx, rz, s } darker ground under and against things
const colliders = [];  // { x, z, r } or { x0, x1, z0, z1 }
const kickables = [];  // things the action's burst can shake: { x, z, kick(strength) }
// Round things drawn from a little above (the fountain): the picture is a flat board standing on
// the front of the basin, but the basin goes a good metre back from there. Whoever stands beside
// it, or at its front corners, is behind the board and in front of the basin's middle: the board
// hid them, feet on the ground in front of it and body behind (one could walk "into" the rim).
// { x, z0 (the board), mid (the middle of the round), half (how far to each side it matters) }
const rounds = [];
// Where to draw someone standing at (x, z): in front of the board if they are in front of the
// round's middle. The order among several people there stays the order of their real depths.
function drawnAt(x, z) {
  for (const r of rounds) if (z > r.mid && z < r.z0 + 0.06 && Math.abs(x - r.x) < r.half) return r.z0 + 0.02 + 0.04 * (z - r.mid) / (r.z0 + 0.06 - r.mid);
  return z;
}
const springs = [];    // { value, speed } pulled back to zero every frame
const pieces = [];
const toLight = [];    // the paper lanterns on the ground, dark until an action reaches them
let xmasTree = null;   // the Christmas tree, in season: it lights when the last of them is lit
const FOOT_ROOM = 0.12, FOOT_BLUR = 0.085, FOOT_DROP = 0.035; // the shade at the foot of a round piece: room around the picture (share of it), blur and drop (world units)
const TURN_GAP = 0.4;    // seconds a hero you do not play keeps a direction before it may turn again
const LIGHT_REACH = 2.1; // how close the action must be to light one: the first action lights exactly one, the others have to be gone to

function spring(stiff = 60, damp = 5) {
  const s = { value: 0, speed: 0, stiff, damp };
  springs.push(s);
  return s;
}

for (const def of SET) {
  const info = world.pieces[def.p];
  const h = def.h, w = (h * info.w) / info.h;
  const far = def.z < -5.5, paper = def.p === 'lantern', xmas = def.id === 'xmas', dark = paper || xmas; // `dark`: starts unlit
  const mat = paper ? lanternMaterial([0.5, 1]) : spriteMaterial(pieceTex[def.p], { glow: def.glow || 0, dim: def.dim || (far ? 0.8 : 1) });
  const mesh = new THREE.Mesh(quad, mat);
  mesh.position.set(def.x, 0, def.z);
  mesh.scale.set(w, h, 1);
  mesh.renderOrder = order(def.z);
  scene.add(mesh);
  const entry = { def, mesh, mat, w, h, far, hole: 0, sway: spring(def.id === 'tree' || xmas ? 30 : 70, def.id === 'tree' || xmas ? 3 : 6) };
  pieces.push(entry);
  if (def.solid === 'house') {
    colliders.push({ x0: def.x - w * 0.47, x1: def.x + w * 0.47, z0: def.z - 1.1, z1: def.z + 0.08 });
    occluders.push({ x: def.x, z: def.z - 0.35, rx: w * 0.62, rz: 1.0, s: 0.6 });
  } else if (def.solid === 'fence') {
    colliders.push({ x0: def.x - w * 0.5, x1: def.x + w * 0.5, z0: def.z - 0.12, z1: def.z + 0.05 });
  } else if (def.solid === 'box') { // as wide as the picture, `depth` deep, its front a little behind the base line
    colliders.push({ x0: def.x - w * 0.42, x1: def.x + w * 0.42, z0: def.z - 0.3 - def.depth, z1: def.z - 0.3 });
  } else if (typeof def.solid === 'number') {
    colliders.push({ x: def.x, z: def.z - (def.back || 0), r: def.solid });
    if (def.round) rounds.push({ x: def.x, z0: def.z, mid: def.z - def.back, half: w / 2 + 0.6 });
  }
  if (def.solid !== 'house' && !far) occluders.push({ x: def.x, z: def.z - (def.back || def.depth || 0) * 0.6, rx: Math.max(0.3, w * 0.52), rz: 0.2 + (def.back || def.depth || 0.1) * 0.9, s: 0.5 });
  if (def.pool) lights.push({ x: def.x, z: def.z + 0.9, r: def.pool[0], i: def.pool[1], level: 1 });
  if (def.lamp || xmas) {
    const light = xmas ? { x: def.x, z: def.z + 0.5, r: 5.2, i: 0.8, level: 0, lamp: true }
      : { x: def.x, z: def.z + 0.05, r: paper ? 3.1 : 4.2, i: paper ? 0.62 : 0.85, level: paper ? 0 : 1, lamp: true };
    lights.push(light);
    // the tree's halo sits on its star, and a wide faint one on its lights
    const glow = xmas ? halo([1.0, 0.72, 0.3], 1.5, 0.3, true) : halo([1.0, 0.55, 0.2], paper ? 1.1 : 2.2, paper ? 0.16 : 0.22);
    glow.position.set(def.x, h * (xmas ? 0.93 : paper ? 0.5 : 0.83), def.z + 0.02);
    glow.renderOrder = order(def.z) + 0.01;
    scene.add(glow);
    Object.assign(entry, { light, halo: glow, flare: spring(40, 4), lit: !dark, level: dark ? 0 : 1 });
    if (xmas) {
      entry.wide = halo([1.0, 0.5, 0.18], h * 1.5, 0.1, true);
      entry.wide.position.set(def.x, h * 0.5, def.z + 0.02);
      entry.wide.renderOrder = order(def.z) + 0.01;
      scene.add(entry.wide);
      xmasTree = entry;
    }
    if (paper) toLight.push(entry);
  }
  if (!far) kickables.push({ x: def.x, z: def.z, kick: (k, d) => {
    entry.sway.speed += k * (def.solid === 'house' ? 0.25 : 1.6) * (Math.random() < 0.5 ? -1 : 1);
    if (entry.flare) entry.flare.speed += k * 9;
    if (paper && !entry.lit && d < LIGHT_REACH) lightUp(entry);
    if (def.id === 'tree') leaves(def.x, h, def.z, 10 + Math.round(k * 8));
    if (def.id === 'fountain') splash(def.x, h * 0.92, def.z - 0.3, k);
  } });
  entry.update = () => {
    mat.uniforms.uSway.value = entry.sway.value / w;
    // A piece between the lens and the hero you play opens a round window on it (see the shader).
    const hides = player && player.mesh.visible && def.window !== false && !far && def.z > player.z + 0.05 && def.z - player.z < h * 2.3 && Math.abs(player.x - def.x) < w * 0.5 + 0.45 && h > 0.6;
    entry.hole += ((hides ? 1 : 0) - entry.hole) * 0.16;
    mat.uniforms.uHoleK.value = entry.hole < 0.01 ? 0 : entry.hole;
    mat.depthWrite = camera.position.z - def.z > cam.dist * 0.58; // fading near the lens: no depth
    if (entry.flare) {
      const f = Math.max(0, entry.flare.value);
      if (dark) entry.level += ((entry.lit ? 1 : 0) - entry.level) * (xmas ? 0.035 : 0.07);
      // an action close to the dark tree makes its bulbs blink for a moment: they can be lit
      const own = xmas ? Math.max(entry.level * (1.15 + 0.1 * Math.sin(clock * 3.1)), Math.min(0.55, f * 0.45)) : paper ? entry.level : def.glow;
      mat.uniforms.uGlow.value = own * (1 + f * 0.8);
      entry.halo.material.uniforms.uPower.value = entry.halo.userData.power * entry.level * (1 + f * 2.5);
      if (entry.wide) entry.wide.material.uniforms.uPower.value = entry.wide.userData.power * entry.level * (1 + f);
      if (xmas) mat.uniforms.uDim.value = 0.62 + 0.38 * entry.level; // unlit, it stands in the shade: its orange bulbs must not read as on
      if (dark && Math.abs(entry.light.level - entry.level) > 0.004) { entry.light.level = entry.level; lightDirty = true; }
    }
  };
  def.entry = entry;
}

// Strings of paper lanterns.
const lanterns = [];
const lineMaterial = new THREE.LineBasicMaterial({ color: 0x0a0a14 });
for (const s of STRINGS) {
  const a = new THREE.Vector3(...s.a), b = new THREE.Vector3(...s.b);
  const at = (t) => a.clone().lerp(b, t).setY(a.y + (b.y - a.y) * t - s.sag * 4 * t * (1 - t));
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(Array.from({ length: 25 }, (_, i) => at(i / 24))), lineMaterial);
  line.renderOrder = order(Math.min(a.z, b.z)) + 0.02;
  scene.add(line);
  for (let i = 0; i < s.n; i++) {
    const p = at((i + 0.5) / s.n), size = 0.4 + 0.08 * ((i * 7) % 3);
    const mesh = new THREE.Mesh(quad, lanternMaterial([0.5, 0])); // hangs from its top
    mesh.position.copy(p); mesh.scale.set(size, size, 1); mesh.renderOrder = order(p.z) + 0.03;
    mesh.material.uniforms.uGlow.value = 0;
    const glow = halo([1.0, 0.5, 0.18], size * 3.0, 0.12);
    glow.material.uniforms.uPower.value = 0;
    glow.renderOrder = order(p.z) + 0.04;
    scene.add(mesh, glow);
    const swing = spring(9, 0.5);
    const light = { x: p.x, z: p.z, r: 2.0, i: 0.06, level: 0 };
    lights.push(light);
    lanterns.push({ mesh, glow, p, size, swing, light, lit: false, level: 0, phase: Math.random() * 6.28 });
    kickables.push({ x: p.x, z: p.z, kick: (k) => { swing.speed += k * 2.2 * (Math.random() < 0.5 ? -1 : 1); sound.ting(Math.random() * 0.2); } });
  }
}

// The light map: one small canvas, read by every shader, painted again when a lantern is lit.
let lightDirty = true;
const lightCanvas = document.createElement('canvas'), K = 10;
lightCanvas.width = LIGHT_RECT.w * K; lightCanvas.height = LIGHT_RECT.d * K;
U.uLight.value = new THREE.CanvasTexture(lightCanvas);
Object.assign(U.uLight.value, { flipY: false, generateMipmaps: false, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter });
function paintLight() {
  const g = lightCanvas.getContext('2d');
  const px = (x) => (x - LIGHT_RECT.x0) * K, pz = (z) => (z - LIGHT_RECT.z0) * K;
  g.globalCompositeOperation = 'source-over';
  g.fillStyle = 'rgb(0,255,0)'; g.fillRect(0, 0, lightCanvas.width, lightCanvas.height);
  g.globalCompositeOperation = 'lighter';
  for (const l of lights) {
    if (l.level < 0.01) continue;
    const grad = g.createRadialGradient(px(l.x), pz(l.z), 0, px(l.x), pz(l.z), l.r * K), v = Math.round(255 * Math.min(1, l.i * l.level));
    grad.addColorStop(0, `rgb(${v},0,0)`); grad.addColorStop(0.35, `rgb(${Math.round(v * 0.45)},0,0)`); grad.addColorStop(1, 'rgb(0,0,0)');
    g.fillStyle = grad; g.fillRect(px(l.x - l.r), pz(l.z - l.r), l.r * 2 * K, l.r * 2 * K);
  }
  g.globalCompositeOperation = 'multiply';
  for (const o of occluders) {
    g.save(); g.translate(px(o.x), pz(o.z)); g.scale(1, o.rz / o.rx);
    const grad = g.createRadialGradient(0, 0, 0, 0, 0, o.rx * K), v = Math.round(255 * (1 - o.s));
    grad.addColorStop(0, `rgb(255,${v},255)`); grad.addColorStop(0.55, `rgb(255,${v},255)`); grad.addColorStop(1, 'rgb(255,255,255)');
    g.fillStyle = grad; g.beginPath(); g.arc(0, 0, o.rx * K, 0, 7); g.fill(); g.restore();
  }
  U.uLight.value.needsUpdate = true;
  lightDirty = false;
}
paintLight();

// Which way a shadow falls at (x, z), and how dark: away from the lamps that reach the spot.
function shadowAt(x, z, skip) {
  let sx = 0, sz = 0;
  for (const l of lights) {
    if (l === skip || l.i * l.level < 0.3) continue;
    const dx = x - l.x, dz = z - l.z, d = Math.hypot(dx, dz) || 0.001;
    const w = l.i * l.level * Math.max(0, 1 - d / (l.r * 1.25)) ** 2;
    sx += (dx / d) * w; sz += (dz / d) * w;
  }
  const m = Math.hypot(sx, sz);
  return m < 0.002 ? { dx: 0, dz: -1, k: 0 } : { dx: sx / m, dz: sz / m, k: Math.min(1, m * 2.4) };
}
// Static shadows of the props, and a dark patch under each lantern set on the ground.
for (const e of pieces) {
  const def = e.def;
  if (def.p === 'lantern') {
    const blob = new THREE.Mesh(flat, blobMaterial());
    blob.position.set(def.x, 0.012, def.z - 0.03); blob.scale.set(e.w * 1.5, 1, e.w * 0.6); blob.renderOrder = 1;
    scene.add(blob);
    continue;
  }
  if (def.foot) { // the share of the picture's height, from the ground up, that touches the ground
    const foot = new THREE.Mesh(quad, footMaterial(e.mat.uniforms.map.value, e.w, e.h, def.foot)), k = 1 + 2 * FOOT_ROOM;
    foot.position.set(def.x, -FOOT_ROOM * e.h, def.z - 0.002); foot.scale.set(e.w * k, e.h * k, 1); foot.renderOrder = order(def.z) - 0.01;
    scene.add(foot);
  }
  if (def.solid === 'house' || e.far || def.shadow === false || !def.solid) continue;
  const s = shadowAt(def.x, def.z, e.light);
  if (s.k < 0.08) continue;
  const m = shadowMesh(e.mat.uniforms);
  m.material.uniforms.uStrength.value = 0.72 * s.k;
  layShadow(m, def.x, def.z, e.w / 2, e.w / 2, e.h * 0.8, s.dx, s.dz);
  scene.add(m);
}

// ---------------------------------------------------------------- particles and thrown things

class Pool {
  constructor(n, add) {
    this.n = n; this.next = 0;
    this.pos = new Float32Array(n * 3); this.tint = new Float32Array(n * 4); this.size = new Float32Array(n);
    this.vel = new Float32Array(n * 3); this.life = new Float32Array(n); this.span = new Float32Array(n).fill(1);
    this.grav = new Float32Array(n); this.flutter = new Float32Array(n);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(this.pos, 3));
    geo.setAttribute('tint', new THREE.BufferAttribute(this.tint, 4));
    geo.setAttribute('size', new THREE.BufferAttribute(this.size, 1));
    this.points = new THREE.Points(geo, new THREE.ShaderMaterial({
      vertexShader: S.poolVert, fragmentShader: S.poolFrag, transparent: true, premultipliedAlpha: true, depthWrite: false,
      uniforms: { uScale: { value: 1 }, uAdd: { value: add ? 1 : 0 } },
    }));
    this.points.frustumCulled = false; this.points.renderOrder = 900;
    scene.add(this.points);
  }
  emit(x, y, z, vx, vy, vz, color, size, life, grav = -3, flutter = 0) {
    const i = this.next; this.next = (i + 1) % this.n;
    this.pos.set([x, y, z], i * 3); this.vel.set([vx, vy, vz], i * 3); this.tint.set([...color, 1], i * 4);
    this.size[i] = size; this.life[i] = this.span[i] = life; this.grav[i] = grav; this.flutter[i] = flutter;
  }
  update(dt, t) {
    for (let i = 0; i < this.n; i++) {
      if (this.life[i] <= 0) continue;
      this.life[i] -= dt;
      const j = i * 3;
      this.vel[j + 1] += this.grav[i] * dt;
      if (this.flutter[i]) { this.vel[j] += Math.sin(t * 5 + i) * this.flutter[i] * dt; if (this.grav[i] < 0) this.vel[j + 1] = Math.max(this.vel[j + 1], -0.7); }
      this.pos[j] += this.vel[j] * dt; this.pos[j + 1] += this.vel[j + 1] * dt; this.pos[j + 2] += this.vel[j + 2] * dt;
      if (this.pos[j + 1] < 0.03) { this.pos[j + 1] = 0.03; this.vel[j] = this.vel[j + 1] = this.vel[j + 2] = 0; }
      this.tint[i * 4 + 3] = Math.max(0, this.life[i] / this.span[i]);
    }
    const a = this.points.geometry.attributes;
    a.position.needsUpdate = a.tint.needsUpdate = a.size.needsUpdate = true;
  }
}
const sparks = new Pool(520, true), bits = new Pool(120, false);
const LEAF = [[0.75, 0.32, 0.08], [0.9, 0.55, 0.1], [0.6, 0.2, 0.07]];
function leaves(x, h, z, n) {
  for (let i = 0; i < n; i++) bits.emit(x + rnd(-0.9, 0.9), h * rnd(0.55, 0.95), z + rnd(0.02, 0.3), rnd(-0.4, 0.4), rnd(-0.2, 0.3), rnd(0, 0.3), LEAF[i % 3], rnd(0.07, 0.11), rnd(2.5, 4.5), -1.2, 2.5);
}
function splash(x, y, z, k) {
  for (let i = 0; i < 26; i++) { const a = rnd(0, 6.28), s = rnd(0.3, 1.1); sparks.emit(x, y, z, Math.cos(a) * s, rnd(1.6, 3.2) * (0.6 + 0.4 * k), Math.sin(a) * s * 0.5, [0.5, 0.75, 1.0], rnd(0.04, 0.07), rnd(0.6, 1.0), -6); }
}

// Fireflies.
const flies = (() => {
  const n = TOUCH ? 70 : 130, pos = new Float32Array(n * 3), seed = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) { pos.set([rnd(-11, 11), rnd(0.3, 3.4), rnd(-6, 6.5)], i * 3); seed.set([Math.random(), Math.random(), Math.random(), Math.random()], i * 4); }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('seed', new THREE.BufferAttribute(seed, 4));
  const points = new THREE.Points(geo, new THREE.ShaderMaterial({
    vertexShader: S.flyVert, fragmentShader: S.flyFrag, transparent: true, premultipliedAlpha: true, depthWrite: false,
    uniforms: { uTime: U.uTime, uScale: { value: 1 }, uPulsePos: U.uPulsePos, uScatter: { value: 0 } },
  }));
  points.frustumCulled = false; points.renderOrder = 890;
  scene.add(points);
  return points;
})();

// Pictures thrown into the scene by an action: loaves, pumpkins, gulls, a cloud. Lit like the set.
const props = Array.from({ length: 48 }, () => { // the action pressed without rest keeps some 33 loaves and pumpkins in the air
  const mat = spriteMaterial(pieceTex.pumpkin, { anchor: [0.5, 0.5], side: 0.8 });
  const mesh = new THREE.Mesh(quad, mat);
  mesh.visible = false;
  scene.add(mesh);
  return { mesh, mat, life: 0 };
});
let nextProp = 0;
function toss(name, o) {
  // a free one if there is one, so that nothing still in the air is taken away and vanishes
  let n = nextProp;
  for (let i = 0; i < props.length && props[n].life > 0; i++) n = (n + 1) % props.length;
  const it = props[n]; nextProp = (n + 1) % props.length;
  const info = world.pieces[name];
  it.mat.uniforms.map.value = pieceTex[name];
  it.mat.uniforms.uGlow.value = o.glow || 0;
  Object.assign(it, { vx: 0, vy: 0, vz: 0, grav: 0, bounce: 0, spin: 0, rot: 0, flap: 1, move: null, fadeIn: 8, owner: null }, o, { name, span: o.life, age: 0, alpha: 1, aspect: info.w / info.h });
  // two pictures on one plane fight over depth (the same action twice in place: striped seams
  // across both clouds). The newer one stands a hair in front, so it is also drawn after.
  let front = -Infinity;
  for (const other of props) if (other !== it && other.life > 0 && Math.abs(other.z - it.z) < 0.03) front = Math.max(front, other.z);
  if (front > -Infinity) it.z = front + 0.03;
  it.mesh.visible = true;
  return it;
}
function updateProps(dt) {
  for (const it of props) {
    if (it.life <= 0) { it.mesh.visible = false; continue; }
    it.life -= dt; it.age += dt;
    if (it.move) it.move(it, dt);
    else {
      it.vy += it.grav * dt;
      it.x += it.vx * dt; it.y += it.vy * dt; it.z += it.vz * dt; it.rot += it.spin * dt;
      const floor = (it.size / it.aspect) * 0.45;
      if (it.y < floor && it.vy < 0) { it.y = floor; it.vy *= -it.bounce; it.vx *= 0.7; it.vz *= 0.7; it.spin *= 0.6; if (Math.abs(it.vy) < 0.6) { it.vy = 0; it.spin = 0; } }
    }
    const s = it.size * Math.min(1, it.age * it.fadeIn);
    it.mesh.position.set(it.x, it.y, it.z);
    it.mesh.rotation.z = it.rot;
    it.mesh.scale.set(s, (s / it.aspect) * it.flap, 1);
    const at = drawnAt(it.x, it.z); // like the heroes: in front of the fountain's board when in front of its middle
    it.mat.uniforms.uPull.value = at - it.z;
    it.mesh.renderOrder = order(at) + 0.06;
    // fades out over its last 0.4 s; given more life while fading, it comes back as gently
    const a = it.alpha = Math.min(1, it.life * 2.5, it.alpha + dt * 2.5);
    it.mat.uniforms.uOpacity.value = a; it.mat.depthWrite = a > 0.97;
  }
}

// Letters of light, for the fox who whispers spells.
const glyphs = (() => {
  const c = document.createElement('canvas'); c.width = 512; c.height = 256;
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.font = 'italic bold 46px Georgia, "Times New Roman", serif';
  const chars = 'abcdefghijklmnopqrstuvwxyz✦✧☾✶⁂✵';
  [...chars].forEach((ch, i) => g.fillText(ch, (i % 8) * 64 + 32, Math.floor(i / 8) * 64 + 34));
  const map = new THREE.CanvasTexture(c);
  const list = Array.from({ length: 24 }, () => {
    const mat = new THREE.ShaderMaterial({
      vertexShader: S.glyphVert, fragmentShader: S.glyphFrag, transparent: true, premultipliedAlpha: true, depthWrite: false,
      uniforms: { map: { value: map }, uFrame: { value: new THREE.Vector4() }, uColor: { value: new THREE.Color(1, 1, 1) }, uPower: { value: 0 } },
    });
    const mesh = new THREE.Mesh(centred, mat);
    mesh.visible = false; mesh.renderOrder = 895;
    scene.add(mesh);
    return { mesh, mat, life: 0 };
  });
  return { list, chars };
})();
function updateGlyphs(dt) {
  for (const gl of glyphs.list) {
    if (gl.life <= 0) { gl.mesh.visible = false; continue; }
    gl.life -= dt;
    const t = gl.span - gl.life - gl.delay;
    if (t < 0) { gl.mesh.visible = false; continue; }
    const k = t / (gl.span - gl.delay), a = gl.a0 + t * 2.4, r = 0.3 + 0.75 * k;
    gl.mesh.visible = true;
    gl.mesh.position.set(gl.x + Math.cos(a) * r, 0.25 + 1.75 * k, gl.z + Math.sin(a) * r * 0.5);
    gl.mesh.scale.setScalar(0.2 + 0.12 * k);
    gl.mat.uniforms.uPower.value = Math.sin(Math.PI * Math.min(1, k)) * 2.2;
  }
}

const emitters = []; // { from, until, fn(dt) } things that keep emitting for a while

// ---------------------------------------------------------------- heroes

const RADIUS = 0.27;
function resolve(x, z, self) {
  for (let pass = 0; pass < 2; pass++) {
    for (const c of colliders) {
      if (c.r !== undefined) {
        const dx = x - c.x, dz = z - c.z, d = Math.hypot(dx, dz), min = c.r + RADIUS;
        if (d < min) { const k = min / (d || 0.001); x = c.x + dx * k; z = c.z + dz * k; }
      } else {
        const nx = Math.max(c.x0, Math.min(x, c.x1)), nz = Math.max(c.z0, Math.min(z, c.z1));
        const dx = x - nx, dz = z - nz, d = Math.hypot(dx, dz);
        if (d < RADIUS) {
          if (d < 0.0001) z = c.z1 + RADIUS; // inside the box: out through its front
          else { x = nx + (dx / d) * RADIUS; z = nz + (dz / d) * RADIUS; }
        }
      }
    }
    if (self) for (const h of heroes) { // heroes do not walk through each other
      if (h === self || !h.mesh.visible) continue;
      const dx = x - h.x, dz = z - h.z, d = Math.hypot(dx, dz);
      if (d < 0.46) { const k = 0.46 / (d || 0.001); x = h.x + dx * k; z = h.z + (d ? dz * k : 0.46); }
    }
    x = Math.max(BOUNDS.x0, Math.min(x, BOUNDS.x1)); z = Math.max(BOUNDS.z0, Math.min(z, BOUNDS.z1));
  }
  return [x, z];
}

const HERO_H = 1.1;    // world height of a hero's cell
const WALK_RATE = 2.25; // the walk is played this much faster than it was made (a slow 1 s cycle)
const SLIP = 1.0;       // ground covered for what the feet show: 1 = the planted foot does not skate
const RUN_FROM = 0.68;   // thumb pressure where the walk breaks into a run
const RUN_SPEED = 2.0;  // every hero runs this fast; each plays its run at the rate that keeps its feet from skating

class Hero {
  constructor(data, tex) {
    this.data = data; this.slug = data.slug; this.tex = tex; this.index = heroes.length;
    this.x = SPAWNS[data.slug].x; this.z = SPAWNS[data.slug].z;
    this.dir = 'front'; this.gait = 'walk'; this.moving = false; this.clock = 0; this.frame = -1; this.hop = -1; this.cool = 0; this.land = 0;
    this.rate = WALK_RATE + data.stats.speed * 0.03;
    this.speed = data.views.side.groundSpeed * HERO_H * this.rate * SLIP;
    // only the profile can measure the ground under a run; the other views take its speed
    // A long stride is played slower and a short one faster, within limits, so that all
    // four cover the same ground: the fox scurries, the cook lopes.
    const stride = data.views.side.run ? (data.views.side.run.groundSpeed * HERO_H * SLIP) / (data.views.side.run.scale || 1) : 0;
    this.runRate = stride ? Math.min(1.7, Math.max(1.0, RUN_SPEED / stride)) : 0;
    this.runSpeed = stride * this.runRate;
    this.mat = spriteMaterial(tex.front, { side: 1 });
    this.mesh = new THREE.Mesh(quad, this.mat);
    this.shadow = shadowMesh(this.mat.uniforms);
    this.blob = new THREE.Mesh(flat, blobMaterial());
    this.blob.renderOrder = 1;
    scene.add(this.mesh, this.shadow, this.blob);
    this.brain = { wait: rnd(0.5, 3), tx: this.x, tz: this.z, stuck: 0, attend: 0, bored: 0, side: 0, turned: 9, block: 0, flipped: false, shy: 0, dodge: null };
    this.pointer = document.createElement('div');
    this.pointer.className = 'far glass'; // a plain mark: an initial read as a key to press
    document.body.append(this.pointer);
    this.face('front');
    this.show(data.views.front.idle);
  }
  view() { return this.dir === 'left' ? 'side' : this.dir; }
  // the sheet being played: the view's run when running and it has one, else its walk
  sheet() { const v = this.data.views[this.view()]; return this.gait === 'run' && v.run ? v.run : v; }
  seen(on) { this.mesh.visible = this.shadow.visible = this.blob.visible = on; }
  face(dir) {
    this.dir = dir;
    const v = this.sheet();
    this.mat.uniforms.map.value = v === this.data.views[this.view()] ? this.tex[this.view()] : this.tex.run[this.view()];
    this.mat.uniforms.uAnchor.value.set(v.anchor[0], v.anchor[1]);
    // a run's cell can hold a smaller body than the walk's: drawn taller by as much, the hero keeps its size
    this.tall = HERO_H / (v.scale || 1);
    this.w = (this.tall * v.cell[0]) / v.cell[1];
    this.frame = -1;
  }
  show(i) {
    if (i === this.frame) return;
    this.frame = i;
    const v = this.sheet(), tw = v.cols * v.cell[0], th = v.rows * v.cell[1];
    const col = i % v.cols, row = Math.floor(i / v.cols);
    // half a pixel in from the cell's edges, so a neighbouring frame never bleeds in
    this.mat.uniforms.uFrame.value.set(col / v.cols + 0.5 / tw, 1 - (row + 1) / v.rows + 0.5 / th, 1 / v.cols - 1 / tw, 1 / v.rows - 1 / th);
  }
  // Walk along (ix, iz), or stand if both are zero; run if asked and this view has a run.
  // Returns true when a foot lands.
  walk(ix, iz, dt, run = false) {
    const len = Math.hypot(ix, iz);
    if (len < 0.15) {
      if (this.moving) { this.moving = false; this.clock = 0; }
      if (this.gait !== 'walk') { this.gait = 'walk'; this.face(this.dir); }
      this.show(this.data.views[this.view()].idle);
      return false;
    }
    // Dead bands: a thumb hovering on a boundary must not flip the view or the gait every frame.
    const profile = this.dir === 'side' || this.dir === 'left';
    const dir = Math.abs(ix) >= Math.abs(iz) * (this.moving && profile ? 0.62 : this.moving ? 1.0 : 0.8) ? (ix > 0 ? 'side' : 'left') : iz > 0 ? 'front' : 'back';
    const canRun = run && this.runSpeed && this.data.views[dir === 'left' ? 'side' : dir].run;
    const gait = canRun && len > (this.gait === 'run' ? RUN_FROM - 0.16 : RUN_FROM) ? 'run' : 'walk';
    if (dir !== this.dir || gait !== this.gait) { if (gait !== this.gait) this.clock = 0; this.gait = gait; this.face(dir); }
    this.moving = true;
    const k = Math.min(1, len), v = this.sheet(), before = Math.floor(this.clock);
    // One pace for the body and for the cycle: whatever the pressure, the ground covered is the
    // ground the feet show. (They used to follow two different curves and agreed only at full
    // pressure: every lighter touch skated.)
    const pace = gait === 'run' ? 0.75 + 0.25 * Math.min(1, Math.max(0, (k - 0.5) / 0.5)) : 0.6 + 0.4 * Math.min(1, Math.max(0, (k - 0.15) / 0.5));
    const rate = (gait === 'run' ? this.runRate : this.rate) * pace;
    const speed = (gait === 'run' ? this.runSpeed : this.speed) * pace;
    [this.x, this.z] = resolve(this.x + (ix / len) * speed * dt, this.z + (iz / len) * speed * dt, this);
    this.clock += dt * v.fps * rate;
    const now = Math.floor(this.clock);
    this.show(now % v.frames);
    const half = v.frames / 2;
    const landed = Math.floor(before / half) !== Math.floor(now / half);
    if (landed && treads) { // left, right, left: each a little to its side and ahead of the body
      const ux = ix / len, uz = iz / len;
      this.foot = -(this.foot || 1);
      treads.press(this.x + ux * 0.06 + uz * 0.065 * this.foot, this.z + uz * 0.06 - ux * 0.065 * this.foot, Math.atan2(ux, uz));
    }
    return landed;
  }
  lookAt(o) {
    const dx = o.x - this.x, dz = o.z - this.z;
    // a dead band, as in walk(): someone circling on a diagonal must not flip the view back and forth
    const profile = this.dir === 'side' || this.dir === 'left';
    const dir = Math.abs(dx) > Math.abs(dz) * (profile ? 0.75 : 1.33) ? (dx > 0 ? 'side' : 'left') : dz > 0 ? 'front' : 'back';
    if (dir !== this.dir) { this.face(dir); this.show(this.data.views[this.view()].idle); }
  }
  // What the brain asks goes through here. A hero you do not play turns at most about three
  // times a second: asked to turn sooner, it stands for a moment instead. Against an obstacle or
  // around the player its rules could ask for a new direction every frame, and it shook.
  steer(ix, iz, dt) {
    const b = this.brain, want = !ix && !iz ? this.dir : Math.abs(ix) >= Math.abs(iz) ? (ix > 0 ? 'side' : 'left') : iz > 0 ? 'front' : 'back';
    if (want !== this.dir) { if (b.turned < TURN_GAP) return this.walk(0, 0, dt); b.turned = 0; }
    return this.walk(ix, iz, dt);
  }
  // Someone else's life: wait, pick a spot, go there; stop and look when the player comes close.
  think(dt) {
    const b = this.brain, toPlayer = Math.hypot(player.x - this.x, player.z - this.z);
    const dx = this.x - player.x, dz = this.z - player.z;
    b.turned += dt; b.shy -= dt;
    // standing between the lens and the one you play, it would hide them: move to one side
    if (dz > 0 && dz < 1.0 && Math.abs(dx) < 0.44 && b.shy <= 0) b.side = b.side || (dx >= 0 ? 1 : -1); else if (Math.abs(dx) > 0.5 || dz <= 0 || dz > 1.2) { b.side = 0; b.flipped = false; }
    if (b.side) {
      const px = this.x;
      this.steer(b.side * 0.4, 0, dt);
      // a wall on that side: after a moment against it try the other side, once, then stay put for a while
      if (Math.abs(this.x - px) < this.speed * dt * 0.2) {
        b.block += dt;
        if (b.block > 0.25) { b.block = 0; if (b.flipped) { b.side = 0; b.flipped = false; b.shy = 2.5; } else { b.side = -b.side; b.flipped = true; } }
      } else b.block = 0;
      b.wait = Math.max(b.wait, 0.8);
      return;
    }
    if (toPlayer < 0.62 && player.moving) { // in the way of the one you play: step aside, the same way until it is out
      b.dodge = b.dodge || (Math.abs(dx) > Math.abs(dz) ? [0, dz >= 0 ? 0.4 : -0.4] : [dx >= 0 ? 0.4 : -0.4, 0]);
      this.steer(b.dodge[0], b.dodge[1], dt);
      b.wait = Math.max(b.wait, 0.8);
      return;
    }
    b.dodge = null;
    // stop and look at the one you play when they come close; after three seconds, go on living
    b.bored -= dt;
    const attends = toPlayer < 1.9 && b.bored <= 0;
    if (attends) { b.wait = Math.max(b.wait, 0.8); b.attend += dt; if (b.attend > 3 && b.wait < 50) { b.attend = 0; b.bored = 8; b.wait = 0.2; } }
    if (b.wait > 0) {
      b.wait -= dt;
      this.walk(0, 0, dt);
      if (attends && b.turned >= TURN_GAP) { const was = this.dir; this.lookAt(player); if (this.dir !== was) b.turned = 0; }
      if (b.wait <= 0) { [b.tx, b.tz] = resolve(rnd(BOUNDS.x0, BOUNDS.x1), rnd(BOUNDS.z0, BOUNDS.z1 - 0.8)); b.stuck = 0; }
      return;
    }
    const tx = b.tx - this.x, tz = b.tz - this.z, d = Math.hypot(tx, tz), px = this.x, pz = this.z;
    if (d < 0.15) { b.wait = rnd(1.5, 5); return; }
    // walk like a board game piece: along one axis, then the other
    const ax = Math.abs(tx) > 0.12 && (Math.abs(tz) < 0.12 || b.axis === 'x');
    b.axis = Math.abs(tx) < 0.12 ? 'z' : Math.abs(tz) < 0.12 ? 'x' : b.axis || 'x';
    this.steer(ax ? Math.sign(tx) * 0.4 : 0, ax ? 0 : Math.sign(tz) * 0.4, dt); // strolling: a pressure of 0.4 is a pace of 0.8
    // blocked: after a moment try the other axis (it used to swap axis every blocked frame), and give up after 0.6 s in all
    if (Math.hypot(this.x - px, this.z - pz) < this.speed * dt * 0.3) { b.stuck += dt; b.block += dt; if (b.block > 0.2) { b.block = 0; b.axis = b.axis === 'x' ? 'z' : 'x'; } } else b.block = 0;
    if (b.stuck > 0.6) b.wait = rnd(0.4, 1.5);
  }
  place(t, dt) {
    let y = 0, squash = 1;
    if (this.hop >= 0) {
      this.hop += dt / 0.42;
      if (this.hop >= 1) { this.hop = -1; this.land = 0.16; } else { y = 0.5 * 4 * this.hop * (1 - this.hop); squash = 1 + 0.1 * Math.sin(this.hop * Math.PI); }
    }
    if (this.land > 0) { this.land -= dt; squash = 1 - 0.09 * Math.sin((this.land / 0.16) * Math.PI); }
    const breathe = this.moving ? 1 : 1 + 0.012 * Math.sin(t * 2.2 + this.index * 1.7);
    this.mesh.position.set(this.x, y, this.z);
    this.mesh.scale.set((this.dir === 'left' ? -1 : 1) * this.w * (2 - squash), this.tall * squash * breathe, 1);
    const at = drawnAt(this.x, this.z);
    this.mat.uniforms.uPull.value = at - this.z;
    this.mesh.renderOrder = order(at) + 0.05;
    const s = shadowAt(this.x, this.z), v = this.sheet();
    const left = v.anchor[0] * this.w, right = this.w - left, flip = this.dir === 'left';
    this.shadow.material.uniforms.uFlip.value = flip ? 1 : 0;
    this.shadow.material.uniforms.uStrength.value = 0.85 * s.k * (1 - y);
    layShadow(this.shadow, this.x, this.z, flip ? right : left, flip ? left : right, HERO_H * (0.75 + y), s.dx, s.dz);
    this.blob.position.set(this.x, 0.015, this.z - 0.02);
    this.blob.scale.set(0.75 * (1 - y * 0.5), 1, 0.36 * (1 - y * 0.5));
  }
}

// A ring of its own colour under the hero you play: in a group, you know which one is you.
const ring = new THREE.Mesh(flat, new THREE.ShaderMaterial({
  vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: 'uniform vec3 uColor; uniform float uPower; varying vec2 vUv; void main(){ float r = length(vUv - 0.5) * 2.0; float k = smoothstep(0.13, 0.0, abs(r - 0.82)) * uPower; gl_FragColor = vec4(uColor * k, 0.0); }',
  uniforms: { uColor: { value: new THREE.Color(1, 1, 1) }, uPower: { value: 0.5 } }, transparent: true, premultipliedAlpha: true, depthWrite: false,
}));
ring.renderOrder = 1.5;
scene.add(ring);

function addHero(data, tex) {
  const h = new Hero(data, tex);
  heroes.push(h);
  kickables.push({ hero: h, get x() { return h.x; }, get z() { return h.z; }, kick: () => { if (h !== player && h.hop < 0) { h.hop = 0; h.brain.wait = Math.max(h.brain.wait, 1.2); } } });
  return h;
}

// ---------------------------------------------------------------- input

const keys = new Set();
const stick = { on: false, id: null, x0: 0, y0: 0, x: 0, y: 0 };
const press = { t: 0, x: 0, y: 0 };
let wantSwap = false, wantAct = false, touched = false, near = null;
// The controls leave by themselves a few seconds after the first key; a button (or H) brings them back and puts them away.
let hintTimer = 0;
function showHint(on) { clearTimeout(hintTimer); $('hint').classList.toggle('off', !on); $('keys').setAttribute('aria-pressed', on); }
$('keys').addEventListener('click', () => showHint($('hint').classList.contains('off')));
const firstTouch = () => { if (!touched) { touched = true; hintTimer = setTimeout(() => showHint(false), 7000); } sound.start(); };
// A browser lets sound start only inside a "user gesture". A key press is one; on a phone the
// start of a touch is not, its end is. So the sound is asked for on both.
for (const type of ['pointerup', 'touchend', 'click']) addEventListener(type, () => { if (touched) sound.start(); }, { passive: true });
document.addEventListener('visibilitychange', () => sound.pause(document.hidden));
addEventListener('keydown', (e) => {
  if (e.target.closest?.('#roster')) return;
  // the field looks like one you can type in: with its list open, letters must not steer, act or mute
  if ($('roster').classList.contains('open') && e.code !== 'Escape') {
    // Space on the field would close the list (it is a button) and the next letters would steer: the list stays, and its note lights up
    if (e.code === 'Space' && e.target === $('field')) e.preventDefault();
    if (e.key.length === 1) $('roster').querySelector('p').classList.add('nudge');
    return;
  }
  if (locked) return; // the opening line is up
  firstTouch();
  keyCap(e.code, true);
  if (e.code === 'KeyE' || e.code === 'Enter') wantSwap = true;
  else if (e.code === 'Space') { wantAct = true; e.preventDefault(); }
  else if (e.code === 'KeyM') $('mute').click();
  else if (e.code === 'KeyH') $('keys').click();
  else if (e.code === 'Escape') openRoster(false);
  else keys.add(e.code);
  if (e.code.startsWith('Arrow')) e.preventDefault();
});
addEventListener('keyup', (e) => { keys.delete(e.code); keyCap(e.code, false); });
addEventListener('blur', () => { keys.clear(); for (const k of $('hint').querySelectorAll('kbd.down')) k.classList.remove('down'); });
canvas.addEventListener('pointerdown', (e) => {
  firstTouch(); openRoster(false);
  Object.assign(press, { t: e.timeStamp, x: e.clientX, y: e.clientY });
  if (e.pointerType === 'mouse' || stick.on) return;
  Object.assign(stick, { on: true, id: e.pointerId, x0: e.clientX, y0: e.clientY, x: 0, y: 0 });
  canvas.setPointerCapture(e.pointerId);
  const el = $('stick'); el.style.left = `${e.clientX}px`; el.style.top = `${e.clientY}px`; el.classList.add('on');
});
canvas.addEventListener('pointermove', (e) => {
  if (!stick.on || e.pointerId !== stick.id) return;
  let dx = e.clientX - stick.x0, dy = e.clientY - stick.y0;
  const d = Math.hypot(dx, dy), max = 46;
  if (d > max) { dx *= max / d; dy *= max / d; }
  stick.x = dx / max; stick.y = dy / max;
  $('stick').firstElementChild.style.transform = `translate(${dx}px, ${dy}px)`;
});
const probe = new THREE.Vector3();
const onScreen = (x, y, z) => { probe.set(x, y, z).project(camera); return [((probe.x + 1) / 2) * innerWidth, ((1 - probe.y) / 2) * innerHeight]; };
const release = (e) => {
  // a short tap on the hero next to you plays it
  if (near && e.timeStamp - press.t < 350 && Math.hypot(e.clientX - press.x, e.clientY - press.y) < 12) {
    const [sx, sy] = onScreen(near.x, HERO_H * 0.55, near.z);
    if (Math.hypot(e.clientX - sx, e.clientY - sy) < Math.max(44, innerHeight * 0.09)) wantSwap = true;
  }
  if (e.pointerId !== stick.id) return;
  stick.on = false; stick.x = stick.y = 0;
  $('stick').classList.remove('on'); $('stick').firstElementChild.style.transform = '';
};
canvas.addEventListener('pointerup', release);
canvas.addEventListener('pointercancel', release);
$('act').addEventListener('pointerdown', (e) => { e.preventDefault(); firstTouch(); wantAct = true; });
$('swap').addEventListener('pointerdown', (e) => { e.preventDefault(); firstTouch(); wantSwap = true; });
$('tag').addEventListener('click', () => { firstTouch(); wantSwap = true; });
$('mute').addEventListener('click', () => { sound.start(); const off = sound.toggle(); $('mute').classList.toggle('off', off); $('mute').setAttribute('aria-pressed', !off); });

function inputVector() {
  let x = stick.x, z = stick.y;
  if (keys.has('ArrowLeft') || keys.has('KeyA')) x -= 1;
  if (keys.has('ArrowRight') || keys.has('KeyD')) x += 1;
  if (keys.has('ArrowUp') || keys.has('KeyW')) z -= 1;
  if (keys.has('ArrowDown') || keys.has('KeyS')) z += 1;
  if (Q.has('walk')) { const [wx, wz] = Q.get('walk').split(',').map(Number); x += wx; z += wz || 0; }
  return [x, z];
}

// ---------------------------------------------------------------- interface

let typer = null, flying = null, showing = 0; // both follow the world's clock, so a film stepped by hand shows them too

// The letters of the sentence fly between the field and the hero: down when the hero is made
// from it (the page opens), up when you take over a hero and its sentence comes to the field.
function flyLetters(hero, down, done) {
  const el = $('sentence'), node = el.firstChild, token = showing;
  if (!node || !el.animate) return done();
  const font = getComputedStyle(el).font, range = document.createRange(), text = node.textContent;
  const [hx, hy] = onScreen(hero.x, HERO_H * 0.55, hero.z);
  let last = 0;
  flying = { start: clock, anims: [] };
  for (let i = 0; i < text.length; i++) {
    if (text[i] === ' ') continue;
    range.setStart(node, i); range.setEnd(node, i + 1);
    const r = range.getBoundingClientRect(), s = document.createElement('span');
    s.textContent = text[i]; s.style.font = font;
    $('fly').append(s);
    const at = `translate(${r.left}px, ${r.top}px) scale(1)`, to = `translate(${hx + rnd(-16, 16)}px, ${hy + rnd(-26, 12)}px) scale(0.4)`;
    const delay = i * (down ? 15 : 9);
    last = delay + 640;
    const anim = s.animate(down ? [{ transform: at, opacity: 1 }, { transform: to, opacity: 0.1 }] : [{ transform: to, opacity: 0.1 }, { transform: at, opacity: 1 }],
      { duration: 640, delay, easing: down ? 'cubic-bezier(0.55, 0, 0.85, 0.45)' : 'cubic-bezier(0.2, 0.7, 0.3, 1)', fill: 'both' });
    if (MANUAL) { anim.pause(); flying.anims.push(anim); }
  }
  queue.push({ at: clock + (down ? last - 140 : last) / 1000, fn: () => { if (token !== showing) return; flying = null; $('fly').replaceChildren(); done(); } });
}
// mode: 'instant', 'type' (typed, then the letters fly down to the hero), 'rise' (they fly up from it)
function showHero(hero, mode, done) {
  const d = hero.data, el = $('sentence'), token = ++showing;
  typer = flying = null;
  $('fly').replaceChildren();
  el.style.color = ''; el.classList.remove('typing');
  $('name').textContent = d.name; $('class').textContent = d.class;
  if (mode === 'instant') { el.textContent = d.sentence; $('card').classList.remove('off'); return; }
  $('card').classList.add('off');
  const finish = () => {
    if (token !== showing) return;
    el.style.color = '';
    $('card').classList.remove('off');
    done?.();
  };
  if (mode === 'rise') { el.textContent = d.sentence; el.style.color = 'transparent'; flyLetters(hero, false, finish); return; }
  el.textContent = ''; el.classList.add('typing');
  typer = { text: d.sentence, n: 0, start: clock, done: () => { el.classList.remove('typing'); flyLetters(hero, true, finish); } };
}
function typeOn() {
  const n = Math.min(typer.text.length, Math.floor((clock - typer.start) / 0.024));
  if (n === typer.n) return;
  typer.n = n;
  $('sentence').textContent = typer.text.slice(0, n);
  if (n >= typer.text.length) { const t = typer; typer = null; t.done(); }
}
$('roster').innerHTML = world.heroes.map((d) => `<button role="option" data-slug="${d.slug}"><em>&ldquo;${d.sentence}&rdquo;</em><small>${d.name}, ${d.class}</small></button>`).join('')
  + '<p>Each hero here was made from its sentence alone, ahead of time. Nothing is generated while you play, and typing does nothing. <a href="/making-of.html">How they were made</a></p>';
function openRoster(open) {
  $('roster').classList.toggle('open', open); $('field').setAttribute('aria-expanded', open);
  $('roster').querySelector('p').classList.remove('nudge');
  if (!open) document.activeElement?.blur?.(); // or the next Space would open the list again and not act
}
// a button answers Space when the key comes up: with the list open, that must not close it
$('field').addEventListener('keyup', (e) => { if (e.code === 'Space' && $('roster').classList.contains('open')) e.preventDefault(); });
$('field').addEventListener('click', () => { firstTouch(); openRoster(!$('roster').classList.contains('open')); });
$('roster').addEventListener('click', (e) => {
  const b = e.target.closest('button'), hero = b && heroes.find((h) => h.slug === b.dataset.slug);
  openRoster(false);
  if (hero) become(hero);
});
$('hint').innerHTML = TOUCH
  ? 'Drag to move &middot; &#10022; to act &middot; tap a hero next to you to play it'
  : 'Run <kbd class="arrows" data-k="Arrow">&larr;&uarr;&darr;&rarr;</kbd> &middot; Walk <kbd data-k="Shift">Shift</kbd> &middot; Act <kbd data-k="Space">Space</kbd> &middot; Play the hero next to you <kbd data-k="KeyE">E</kbd>';
// The keys of that line light up while they are held: it answers the first press, and shows which key did what.
const KEY_OF = { KeyW: 'Arrow', KeyA: 'Arrow', KeyS: 'Arrow', KeyD: 'Arrow', Enter: 'KeyE' };
const capOf = (code) => KEY_OF[code] || code.replace(/^(Arrow|Shift).*/, '$1');
const keyCap = (code, down) => { const k = capOf(code); $('hint').querySelector(`kbd[data-k="${k}"]`)?.classList.toggle('down', down || [...keys].some((c) => capOf(c) === k)); }; // two arrows held, one let go: still lit

let counted = -1;
function showCount() {
  const lit = toLight.filter((e) => e.lit).length, el = $('count');
  el.innerHTML = lit === toLight.length ? (TOUCH ? '&#10022; All lit &middot; <u>again</u> &middot; <a href="/making-of.html">making-of</a>' : '&#10022; The whole town is lit &middot; <u>again</u> &middot; <a href="/making-of.html">how it was made</a>') : `<i></i><b>${lit}</b> / ${toLight.length} lanterns lit`;
  el.style.setProperty('--lit', lit / toLight.length); // the small lamp of the counter brightens with the town
  el.classList.add('on'); el.classList.toggle('done', lit === toLight.length);
  // one more lantern: the number jumps (the class is taken off and put back so that it plays every time)
  if (lit > counted && counted >= 0) { el.classList.remove('bump'); void el.offsetWidth; el.classList.add('bump'); }
  counted = lit;
}

function become(hero) {
  if (hero === player) return;
  player.brain.wait = rnd(2, 4);
  player = hero;
  sound.swap();
  arrive(hero);
  showHero(hero, 'rise');
}
// The puff of light a hero appears in: when you take it over, when it joins the town.
// The page opens on a line that says what there is to do here, over the town darkened by a veil.
// Nothing can be steered meanwhile, so the line is not missed; it does not stay: its letters come
// apart into the same warm lights that float over the square, the veil lifts, the hero is written.
const SAY = 'Use your powers to light up the town', SAY_HOLD = 3.0;
const OPENING = !SHOT && Q.get('say') !== '0'; // ?say=0 skips it
let locked = false;
let said = null; // its animations, which follow the world's clock when a film is stepped by hand
const lens = new THREE.Vector3();
function say(text, leaving) {
  const el = $('say');
  if (!el.animate) return leaving?.();
  el.replaceChildren(); el.setAttribute('aria-label', text);
  const letters = [], mine = (said = { anims: [] });
  for (const word of text.split(' ')) {
    const w = document.createElement('span');
    w.className = 'w'; w.setAttribute('aria-hidden', 'true');
    for (const ch of word) { const s = document.createElement('span'); s.textContent = ch; w.append(s); letters.push(s); }
    el.append(w, ' ');
  }
  const run = (s, frames, opts) => { const a = s.animate(frames, { fill: 'both', ...opts }); if (MANUAL) { a.pause(); mine.anims.push({ a, start: clock }); } };
  letters.forEach((s, i) => run(s, [{ opacity: 0, transform: 'translateY(14px)', filter: 'blur(6px)' }, { opacity: 1, transform: 'none', filter: 'blur(0px)' }],
    { duration: 650, delay: i * 20, easing: 'cubic-bezier(0.2, 0.7, 0.3, 1)' }));
  queue.push({ at: clock + SAY_HOLD, fn: () => {
    if (said !== mine) return;
    leaving?.();
    letters.forEach((s, i) => {
      const delay = i * 30 + rnd(0, 140);
      run(s, [{ opacity: 1, transform: 'none', filter: 'blur(0px)' }, { opacity: 0, transform: `translate(${rnd(-10, 10)}px, ${rnd(-36, -14)}px) scale(0.5)`, filter: 'blur(3px)' }],
        { duration: 700, delay, easing: 'cubic-bezier(0.5, 0, 0.8, 0.5)' });
      queue.push({ at: clock + (delay + 260) / 1000, fn: () => lettersToLights(s) });
    });
    queue.push({ at: clock + (letters.length * 30 + 1100) / 1000, fn: () => { if (said === mine) { said = null; el.replaceChildren(); } } });
  } });
}
// Where a letter was on the page, a few lights appear in the scene, a little in front of the hero, and drift up.
function lettersToLights(s) {
  const r = s.getBoundingClientRect(), view = renderer.domElement.getBoundingClientRect();
  if (!r.width || !view.width) return;
  for (let k = 0; k < (TOUCH ? 2 : 3); k++) {
    lens.set(((r.left + rnd(0, r.width) - view.left) / view.width) * 2 - 1, 1 - ((r.top + rnd(0.2, 0.8) * r.height - view.top) / view.height) * 2, 0.5)
      .unproject(camera).sub(camera.position).normalize().multiplyScalar(cam.dist * 0.8).add(camera.position);
    sparks.emit(lens.x, lens.y, lens.z, rnd(-0.12, 0.12), rnd(0.08, 0.3), 0, [1.0, 0.74, 0.34], rnd(0.05, 0.09), rnd(2.2, 4.4), 0.02, 0.5);
  }
}
function arrive(hero) {
  hero.seen(true);
  hero.hop = 0;
  const c = TINT[hero.slug];
  for (let i = 0; i < 26; i++) { const a = (i / 26) * 6.28; sparks.emit(hero.x + Math.cos(a) * 0.35, 0.1, hero.z + 0.05, Math.cos(a) * 0.5, rnd(1.2, 2.6), 0, c, rnd(0.04, 0.07), rnd(0.5, 0.9), -1.5); }
}

// ---------------------------------------------------------------- the action

let clock = 0;
const queue = []; // { at, fn }
const pulse = { t: 9, x: 0, z: 0, reach: 6, color: [1, 1, 1] };
const flash = { t: 9, x: 0, y: 0, z: 0 };
let finished = false;

function lightUp(entry) {
  entry.lit = true;
  entry.flare.speed += 14;
  sound.ting(); sound.ting(0.09);
  for (let i = 0; i < 14; i++) { const a = rnd(0, 6.28); sparks.emit(entry.def.x, entry.h * 0.6, entry.def.z + 0.03, Math.cos(a) * 0.6, rnd(0.6, 2.0), Math.sin(a) * 0.3, [1.0, 0.7, 0.3], rnd(0.03, 0.06), rnd(0.5, 1.0), -1.2); }
  // and its share of the strings overhead, nearest first: the town lights up as you go
  const dark = lanterns.filter((l) => !l.lit && !l.due), left = toLight.filter((e) => !e.lit).length + 1;
  const far = (l) => Math.hypot(l.p.x - entry.def.x, l.p.z - entry.def.z);
  dark.sort((a, b) => far(a) - far(b)).slice(0, Math.ceil(dark.length / left)).forEach((l, i) => {
    l.due = true;
    queue.push({ at: clock + 0.35 + i * 0.12, fn: () => { l.lit = true; l.due = false; l.swing.speed += rnd(-0.5, 0.5); sound.ting(); } });
  });
  showCount();
  if (!finished && toLight.every((e) => e.lit)) { finished = true; queue.push({ at: clock + 1.4, fn: finale }); }
}
// Every lantern is lit: the camera draws back over the whole square, paper lanterns rise into
// the sky, the heroes jump for joy, and the town says so.
function finale() {
  sound.finale();
  cam.wideUntil = clock + 10;
  $('fin').classList.add('on');
  queue.push({ at: clock + 6.5, fn: () => $('fin').classList.remove('on') });
  for (const l of lanterns) l.swing.speed += rnd(-1.6, 1.6);
  for (const e of pieces) if (e.flare) e.flare.speed += 10;
  if (xmasTree) queue.push({ at: clock + 1.1, fn: lightTree });
  for (let i = 0; i < 14; i++) queue.push({ at: clock + 0.3 + i * 0.4, fn: () => {
    const x0 = rnd(-7.5, 7.5), ph = rnd(0, 6.28), up = rnd(0.5, 0.8);
    toss('lantern', { x: x0, y: rnd(0.3, 1.2), z: rnd(-4.2, 2.5), size: rnd(0.42, 0.6), life: 9.5, fadeIn: 1.5, glow: 1,
      move: (it, dt) => { it.y += up * dt; it.x = x0 + 0.3 * Math.sin(it.age * 0.8 + ph); it.rot = 0.12 * Math.sin(it.age * 1.1 + ph); } });
  } });
  heroes.forEach((h, i) => [0, 1, 2].forEach((k) => queue.push({ at: clock + 0.5 + i * 0.18 + k * 1.1, fn: () => { if (h.hop < 0) h.hop = 0; } })));
  emitters.push({ from: clock, until: clock + 8, fn: () => {
    if (Math.random() < 0.6) { const l = lanterns[Math.floor(Math.random() * lanterns.length)]; sparks.emit(l.p.x + rnd(-0.1, 0.1), l.p.y, l.p.z, rnd(-0.08, 0.08), rnd(0.4, 0.8), 0, [1.0, 0.62, 0.26], rnd(0.1, 0.18), rnd(4, 6), 0.02, 0.5); }
  } });
}
// The Christmas tree comes on last: its bulbs and its star, a burst of gold from the star, and
// sparkles that keep rising around it for as long as it is lit.
function lightTree() {
  const e = xmasTree, { x, z } = e.def;
  e.lit = true;
  e.flare.speed += 18; e.sway.speed += 0.5;
  sound.ting(); sound.ting(0.12); sound.ting(0.24);
  for (let i = 0; i < 40; i++) { const a = rnd(0, 6.28), s = rnd(0.4, 1.9); sparks.emit(x, e.h * 0.93, z + 0.05, Math.cos(a) * s, rnd(0.2, 2.6), Math.sin(a) * s * 0.4, [1.0, 0.8, 0.35], rnd(0.035, 0.07), rnd(0.8, 1.7), -1.6); }
  treeSparkles();
}
function treeSparkles() {
  const e = xmasTree, { x, z } = e.def;
  if (e.sparkles) return;
  e.sparkles = true;
  emitters.push({ from: clock, until: Infinity, fn: () => {
    if (e.lit && Math.random() < 0.22) { const y = rnd(0.25, 0.95); sparks.emit(x + rnd(-0.5, 0.5) * e.w * (1.05 - y), e.h * y, z + 0.06, rnd(-0.05, 0.05), rnd(0.15, 0.4), 0, [1.0, 0.78, 0.4], rnd(0.03, 0.06), rnd(1.2, 2.4), 0.02, 0.4); }
  } });
}
// Clicking the counter once the town is lit puts the lanterns out, to do it again.
$('count').addEventListener('click', (e) => {
  if (e.target.closest('a') || !finished || clock < cam.wideUntil) return;
  finished = false;
  for (const e of toLight) e.lit = false;
  for (const l of lanterns) l.lit = false;
  if (xmasTree) xmasTree.lit = false;
  showCount();
});

// What each hero's action adds to the common burst: it comes from its sentence.
const SPECIAL = {
  // "a retired pirate cook": pumpkins and loaves fly out and bounce
  cook(hero) {
    for (let i = 0; i < 9; i++) {
      const a = rnd(0, 6.28), s = rnd(0.9, 2.3), name = i % 2 ? 'loaf' : 'pumpkin';
      toss(name, { x: hero.x, y: 0.7, z: hero.z + 0.04 + i * 0.002, vx: Math.cos(a) * s, vy: rnd(3.2, 5), vz: Math.sin(a) * s * 0.55, grav: -9.5, bounce: 0.5, spin: rnd(-6, 6), size: name === 'loaf' ? 0.42 : 0.34, life: rnd(3, 4) });
    }
  },
  // "who talks to seagulls": a flight of gulls crosses the square over his head
  keeper(hero) {
    const dir = Math.random() < 0.5 ? 1 : -1;
    for (let i = 0; i < 6; i++) {
      const y0 = rnd(1.7, 3.0), ph = rnd(0, 6.28);
      toss('seagull', { x: hero.x - dir * (8 + i * 1.1), y: y0, z: hero.z + rnd(-1.4, 0.3), size: rnd(0.95, 1.3), life: 4.4, fadeIn: 3,
        move: (it, dt) => { it.x += dir * 5 * dt; it.y = y0 + 0.25 * Math.sin(it.age * 3 + ph); it.flap = 0.7 + 0.35 * Math.sin(it.age * 15 + ph); } });
    }
    if (sound.ctx) [0, 0.22, 0.5, 0.71].forEach((d) => sound.tone(1250 + rnd(-150, 200), sound.ctx.currentTime + 0.3 + d, { gain: 0.025, decay: 0.22, slide: 0.72, echo: 0.4 }));
  },
  // "who herds clouds": a storm cloud gathers over her, rains, and thunders once.
  // She has one cloud. Called again while it is there, it does not get a second one on top of it
  // (they used to pile up, five deep, each showing through the others' edges): the same cloud
  // comes over to her, stays longer, rains on and thunders again.
  shepherdess(hero) {
    let cloud = hero.cloud;
    if (cloud && cloud.life > 0 && cloud.name === 'cloud' && cloud.owner === hero) {
      Object.assign(cloud, { tx: hero.x, tz: hero.z - 0.12, life: 4.6 });
    } else {
      cloud = hero.cloud = toss('cloud', { x: hero.x, y: 2.3, z: hero.z - 0.12, size: 2.3, life: 4.6, fadeIn: 1.6, owner: hero, tx: hero.x, tz: hero.z - 0.12, rain: null, thunder: -1,
        move: (it, dt) => { const k = 1 - Math.exp(-3 * dt); it.tx += 0.15 * dt; it.x += (it.tx - it.x) * k; it.z += (it.tz - it.z) * k; it.y = 2.3 + 0.05 * Math.sin(it.age * 2); } });
    }
    // one rain and one thunderclap at a time, however often she calls
    const alive = () => cloud.life > 0 && cloud.owner === hero;
    if (cloud.rain && clock <= cloud.rain.until) cloud.rain.until = clock + 4.0;
    else emitters.push(cloud.rain = { from: clock + 0.7, until: clock + 4.0, fn: () => {
      if (alive()) for (let k = 0; k < 5; k++) sparks.emit(cloud.x + rnd(-0.85, 0.85), 2.05, cloud.z + rnd(0.0, 0.5), 0.15, -4.2, 0, [0.6, 0.8, 1.0], rnd(0.04, 0.06), 0.5, -2);
    } });
    if (cloud.thunder < clock) {
      cloud.thunder = clock + 1.5;
      queue.push({ at: cloud.thunder, fn: () => {
        if (!alive()) return;
        Object.assign(flash, { t: 0, x: cloud.x, y: 2.0, z: cloud.z + 0.4 });
        if (sound.ctx) { const t = sound.ctx.currentTime; sound.hiss(t, { gain: 0.2, decay: 1.1, freq: 260, to: 120, q: 0.5 }); sound.hiss(t, { gain: 0.1, decay: 0.12, freq: 2400, q: 0.6 }); }
      } });
    }
  },
  // "who whispers spells": the letters of his sentence rise around him in a spiral
  librarian(hero) {
    const text = hero.data.sentence.replace(/[^a-z]/g, ''), c = TINT.librarian;
    glyphs.list.forEach((gl, i) => {
      const ch = i % 5 === 4 ? 26 + (i % 6) : glyphs.chars.indexOf(text[i % text.length]);
      gl.mat.uniforms.uFrame.value.set((ch % 8) / 8, 1 - (Math.floor(ch / 8) + 1) / 4, 1 / 8, 1 / 4);
      gl.mat.uniforms.uColor.value.setRGB(c[0], c[1], c[2]);
      Object.assign(gl, { life: 2.6 + i * 0.06, span: 2.6 + i * 0.06, delay: i * 0.06, a0: i * 1.1, x: hero.x, z: hero.z });
    });
    if (sound.ctx) [0, 1, 2, 3, 4, 5].forEach((i) => sound.tone(880 * 2 ** (i / 6), sound.ctx.currentTime + 0.15 + i * 0.09, { gain: 0.02, decay: 0.9, echo: 0.8 }));
  },
};

function act(hero) {
  if (hero.cool > 0 || hero.hop >= 0 || !hero.mesh.visible) return;
  hero.cool = 0.95; hero.hop = 0;
  const c = TINT[hero.slug], st = hero.data.stats;
  Object.assign(pulse, { t: 0, x: hero.x, z: hero.z, reach: 4.2 + st.strength * 0.45, color: c });
  sound.act(st.wit > 6 ? 2 : 1);
  const n = 30 + st.charm * 5;
  for (let i = 0; i < n; i++) { const a = rnd(0, 6.28), s = rnd(0.6, 2.6); sparks.emit(hero.x, 0.5, hero.z + 0.05, Math.cos(a) * s, rnd(0.8, 3.4), Math.sin(a) * s * 0.6, c, rnd(0.035, 0.08), rnd(0.6, 1.3), -3.2); }
  for (const k of kickables) {
    if (k.hero === hero) continue;
    const d = Math.hypot(k.x - hero.x, k.z - hero.z);
    if (d < pulse.reach) queue.push({ at: clock + d / 7.5, fn: () => k.kick(1 - 0.6 * (d / pulse.reach), d) });
  }
  SPECIAL[hero.slug]?.(hero);
  if (!$('count').classList.contains('on')) showCount();
}

// ---------------------------------------------------------------- camera and size

const cam = { x: 0, z: 0, dist: 7.6, lift: 1.35, pitch: (13 * Math.PI) / 180, reach: 5, wide: 0, wideUntil: -1 };
const view = { w: 1, h: 1 };
function resize() {
  const w = innerWidth, h = innerHeight, aspect = w / h;
  renderer.setPixelRatio(pixelRatio);
  renderer.setSize(w, h, false);
  const size = renderer.getDrawingBufferSize(new THREE.Vector2());
  post.setSize(size.x, size.y);
  view.w = size.x; view.h = size.y;
  // keep at least 38 degrees across: on an upright phone the picture gets taller, not narrower
  const across = 2 * Math.atan(Math.tan((18 * Math.PI) / 180) * aspect), min = (38 * Math.PI) / 180;
  camera.fov = across >= min ? 36 : Math.min(64, (2 * Math.atan(Math.tan(min / 2) / aspect) * 180) / Math.PI);
  cam.dist = aspect < 1 ? 5.0 : 7.6; cam.lift = aspect < 1 ? 1.05 : 1.35;
  camera.aspect = aspect; camera.updateProjectionMatrix();
  if (aspect < 1) U.uNear.value.set(cam.dist * 0.42, cam.dist * 0.8); else U.uNear.value.set(cam.dist * 0.21, cam.dist * 0.55);
  // the camera stops before the edge of the square, but never so early that the hero leaves the picture
  cam.reach = Math.max(0, BOUNDS.x1 - 0.55 * cam.dist * Math.tan((camera.fov * Math.PI) / 360) * aspect);
  const scale = size.y / (2 * Math.tan((camera.fov * Math.PI) / 360));
  sparks.points.material.uniforms.uScale.value = bits.points.material.uniforms.uScale.value = flies.material.uniforms.uScale.value = scale;
  sky.material.uniforms.uAspect.value = aspect;
}
addEventListener('resize', resize);

function placeCamera(dt, snap) {
  const k = snap ? 1 : 1 - Math.exp(-dt * 3.2);
  // A camera that only chases sits behind a runner, who then sees least where they are going
  // (on a phone the hero was at 70 % of the width). So it aims ahead by what the chase loses,
  // and a little more. The speed is smoothed, and ignored when the hero changes or is moved.
  if (snap || cam.who !== player || !(dt > 0)) { cam.vx = cam.vz = 0; } else {
    const vx = (player.x - cam.px) / dt, vz = (player.z - cam.pz) / dt, e = 1 - Math.exp(-dt * 4);
    if (Math.hypot(vx, vz) < 4) { cam.vx += (vx - cam.vx) * e; cam.vz += (vz - cam.vz) * e; }
  }
  cam.who = player; cam.px = player.x; cam.pz = player.z;
  const lead = 1 / 3.2 + 0.1;
  cam.x += (Math.max(-cam.reach, Math.min(player.x + cam.vx * lead, cam.reach)) - cam.x) * k;
  cam.z += (Math.max(-3.6, Math.min(player.z + cam.vz * lead, 3.3)) - cam.z) * k;
  // the ending: draw back and up, towards the middle of the square
  cam.wide += ((clock < cam.wideUntil ? 1 : 0) - cam.wide) * (snap ? 1 : 1 - Math.exp(-dt * 0.9));
  const wd = cam.wide * cam.wide * (3 - 2 * cam.wide), dist = cam.dist * (1 + 0.55 * wd), lift = cam.lift + 0.9 * wd, pitch = cam.pitch + 0.1 * wd;
  const cx = cam.x * (1 - 0.7 * wd), cz = cam.z + (-0.6 - cam.z) * 0.7 * wd;
  camera.position.set(cx, lift + dist * Math.sin(pitch), cz + dist * Math.cos(pitch));
  camera.lookAt(cx, lift, cz);
  camera.updateMatrixWorld();
  post.pDof.material.uniforms.uMaxBlur.value = post.maxBlur * (1 - 0.8 * wd); // the wide shot is sharp
  // the window opened on the hero you play in whatever stands in front of it, in pixels
  const [bx, by] = onScreen(player.x, 0, player.z), [, ty] = onScreen(player.x, HERO_H, player.z);
  const tall = Math.abs(by - ty) * (view.h / innerHeight);
  U.uHole.value.set((bx / innerWidth) * view.w, (1 - (by + ty) / 2 / innerHeight) * view.h, tall * 0.62, tall * 0.8);
  // where the horizon falls on screen, for the sky
  probe.set(camera.position.x, camera.position.y, camera.position.z - 1000).project(camera);
  const perRad = 1 / Math.tan((camera.fov * Math.PI) / 360);
  sky.material.uniforms.uHorizon.value = probe.y; sky.material.uniforms.uPerRad.value = perRad; sky.material.uniforms.uPan.value = cam.x * 0.012;
}

// ---------------------------------------------------------------- start

player = addHero(firstData, firstTex);
if (Q.has('x')) { player.x = +Q.get('x'); player.z = +Q.get('z') || 0; }
if (Q.has('dir')) player.face(Q.get('dir'));
if (Q.has('lit')) { for (const e of toLight) { e.lit = true; e.level = 1; } for (const l of lanterns) l.lit = true; if (xmasTree) { xmasTree.lit = true; xmasTree.level = 1; treeSparkles(); } }
showCount(); // "0 / 9 lanterns lit" from the start: the goal stays on screen after the hint has gone
resize();

let last = performance.now(), slow = 0, fade = SHOT ? 1 : 0, grade = Q.has('lit') ? 1 : 0;
const others = world.heroes.filter((d) => d !== firstData).map((d) => heroTextures(d).then((tex) => {
  const h = addHero(d, tex);
  if (clock > 0.5) arrive(h); // a newcomer steps into a town already running
}));
if (SHOT || MANUAL) await Promise.all(others);

placeCamera(0, true);
if (!OPENING) $('veil').remove();
if (SHOT) { $('loader').remove(); showHero(player, 'instant'); }
else {
  $('loader').classList.add('off');
  setTimeout(() => $('loader')?.remove(), 1200); // once faded it is only a full-screen picture for the browser to carry
  player.seen(false);
  // the interface comes in when the town is shown: with the veil lifting, or at once when there is no opening line
  const enter = () => document.body.classList.add('in', 'enter');
  const write = () => queue.push({ at: clock + 0.6, fn: () => showHero(player, 'type', () => { locked = false; arrive(player); }) });
  if (OPENING) { locked = true; queue.push({ at: 0.45, fn: () => say(SAY, () => { $('veil')?.classList.remove('on'); enter(); write(); }) }); }
  else { enter(); write(); }
}
const ACT_AT = Q.has('act') ? +Q.get('act') : -1;
const FREEZE = +Q.get('freeze') || 0;

function frame(now) {
  requestAnimationFrame(frame);
  const dt = FREEZE && clock >= FREEZE ? 0 : Math.min(0.1, (now - last) / 1000);
  last = now;
  tick(dt);
  // A device that cannot keep 25 frames a second gets a smaller picture, then no blur.
  slow = dt > 0.04 ? slow + 1 : Math.max(0, slow - 2);
  if (slow > 60 && !SHOT) {
    slow = 0;
    if (pixelRatio > 1) { pixelRatio = Math.max(1, pixelRatio - 0.25); resize(); }
    else if (post.softness) { post.softness = 0; resize(); }
  }
}
function tick(dt) {
  const before = clock;
  clock += dt;
  U.uTime.value = clock;
  U.uFlicker.value = 1 + 0.035 * Math.sin(clock * 11) * Math.sin(clock * 3.7) + 0.02 * Math.sin(clock * 23);
  if (ACT_AT >= 0 && before < ACT_AT && clock >= ACT_AT) wantAct = true;

  // who is close enough to become
  near = null;
  let best = 1.6;
  for (const h of heroes) { if (h === player || !h.mesh.visible) continue; const d = Math.hypot(h.x - player.x, h.z - player.z); if (d < best) { best = d; near = h; } }
  if (locked) wantSwap = wantAct = false;
  if (wantSwap && near) become(near);
  if (wantAct) act(player);
  wantSwap = wantAct = false;

  let [ix, iz] = inputVector();
  if (!player.mesh.visible) ix = iz = 0; // the hero is still being written: nothing to steer yet
  const strolling = keys.has('ShiftLeft') || keys.has('ShiftRight');
  for (const h of heroes) {
    h.cool -= dt;
    if (h === player) { if (h.walk(ix, iz, dt, !strolling)) sound.step(); } else h.think(dt);
    h.place(clock, dt);
  }

  // the burst of the action travels outward; a flash of lightning borrows the same light
  if (pulse.t < 1.2) {
    pulse.t += dt;
    groundUniforms.uRing.value.set(pulse.x, pulse.z, pulse.t * 7.5, Math.max(0, 1 - (pulse.t * 7.5) / pulse.reach) * 1.6);
    flies.material.uniforms.uScatter.value = Math.sin(Math.min(1, pulse.t / 1.2) * Math.PI);
  }
  flash.t += dt;
  const w1 = pulse.t < 1.2 ? 2.6 * Math.exp(-pulse.t * 4.5) : 0, w2 = flash.t < 0.6 ? 5 * Math.exp(-flash.t * 9) * (0.6 + 0.4 * Math.sin(flash.t * 60)) : 0;
  if (w2 > w1) { U.uPulse.value.set(0.7, 0.8, 1.0, w2); U.uPulsePos.value.set(flash.x, flash.y, flash.z); }
  else { U.uPulse.value.set(pulse.color[0], pulse.color[1], pulse.color[2], w1); U.uPulsePos.value.set(pulse.x, 0.7, pulse.z); }

  if (typer) typeOn();
  if (flying) for (const a of flying.anims) a.currentTime = (clock - flying.start) * 1000;
  if (said) for (const s of said.anims) s.a.currentTime = (clock - s.start) * 1000;
  for (let i = queue.length - 1; i >= 0; i--) if (queue[i].at <= clock) { const q = queue[i]; queue.splice(i, 1); q.fn(); }
  for (let i = emitters.length - 1; i >= 0; i--) { const e = emitters[i]; if (clock > e.until) emitters.splice(i, 1); else if (clock >= e.from && dt > 0) e.fn(dt); }
  for (const s of springs) { s.speed += (-s.stiff * s.value - s.damp * s.speed) * dt; s.value += s.speed * dt; }
  for (const e of pieces) e.update();
  if (lightDirty) paintLight();
  // the fountain runs: a thread of drops from the upper bowl
  if (dt > 0) for (const e of pieces) if (e.def.id === 'fountain' && Math.random() < 0.6) sparks.emit(e.def.x + rnd(-0.03, 0.03) + 0.12, e.h * 0.8, e.def.z + 0.02, rnd(0.05, 0.25), 0, 0, [0.4, 0.6, 0.9], 0.025, 0.42, -6);
  for (const l of lanterns) {
    const a = l.swing.value + 0.07 * Math.sin(clock * 0.9 + l.phase) + 0.03 * Math.sin(clock * 2.3 + l.phase * 2);
    l.mesh.rotation.z = a;
    if (Math.abs((l.lit ? 1 : 0) - l.level) > 0.002) {
      l.level += ((l.lit ? 1 : 0) - l.level) * 0.08;
      l.mesh.material.uniforms.uGlow.value = l.level;
      l.glow.material.uniforms.uPower.value = l.glow.userData.power * l.level;
      l.light.level = l.level; lightDirty = true;
    }
    l.glow.position.set(l.p.x + Math.sin(a) * l.size * 0.5, l.p.y - Math.cos(a) * l.size * 0.5, l.p.z + 0.01);
  }
  sparks.update(dt, clock); bits.update(dt, clock);
  updateProps(dt); updateGlyphs(dt);
  sound.tick();

  const tint = TINT[player.slug];
  ring.visible = player.mesh.visible;
  ring.position.set(player.x, 0.017, player.z - 0.02);
  ring.scale.set(0.92, 1, 0.46);
  ring.material.uniforms.uColor.value.setRGB(tint[0], tint[1], tint[2]);
  ring.material.uniforms.uPower.value = 0.4 + 0.1 * Math.sin(clock * 2.6);
  // the town warms as its lanterns are lit
  const share = toLight.length ? toLight.filter((e) => e.lit).length / toLight.length : 0;
  grade += (share - grade) * Math.min(1, dt * 0.8);
  U.uAmbient.value.setRGB(0.135 + 0.06 * grade, 0.175 + 0.035 * grade, 0.4 - 0.04 * grade);

  placeCamera(dt, false);

  // the name over the hero you could become, and a marker at the edge for those out of the picture
  const tag = $('tag');
  if (near) {
    const [tx, ty] = onScreen(near.x, HERO_H * 1.12, near.z);
    if (tag.dataset.key !== near.slug) { tag.dataset.key = near.slug; tag.innerHTML = `Play as <b>${near.data.name}</b>${TOUCH ? '' : '<kbd>E</kbd>'}`; }
    tag.style.transform = `translate(${tx}px, ${ty}px) translate(-50%, -100%)`;
  }
  tag.classList.toggle('on', !!near);
  $('swap').classList.toggle('on', !!near);
  const aspect = innerWidth / innerHeight, placed = [];
  for (const h of heroes) {
    probe.set(h.x, HERO_H * 0.6, h.z).project(camera);
    const out = h !== player && h.mesh.visible && (Math.abs(probe.x) > 1.02 || Math.abs(probe.y) > 1.02);
    h.pointer.classList.toggle('on', out);
    if (!out) continue;
    const mx = 1 - 46 / innerWidth, top = Math.max(0.2, 1 - 300 / innerHeight), bottom = Math.max(0.2, 1 - 330 / innerHeight);
    const px = Math.max(-mx, Math.min(probe.x, mx)), py = Math.max(-bottom, Math.min(probe.y, top));
    const sx = ((px + 1) / 2) * innerWidth;
    let sy = ((1 - py) / 2) * innerHeight;
    while (placed.some((q) => Math.abs(q[0] - sx) < 34 && Math.abs(q[1] - sy) < 34)) sy -= 36;
    placed.push([sx, sy]);
    h.pointer.style.transform = `translate(${sx}px, ${sy}px)`;
    h.pointer.style.setProperty('--turn', `${Math.atan2(probe.x * aspect, probe.y)}rad`);
  }

  fade = Math.min(1, fade + dt / 0.9);
  const focus = Math.hypot(camera.position.y - 0.5, camera.position.z - player.z, camera.position.x - player.x);
  post.render(scene, camera, focus, clock, fade * fade * (3 - 2 * fade));
}
if (MANUAL) tick(0); else requestAnimationFrame(frame);
window.__world = {
  step: tick, keys, stick, heroes, lanterns, toLight, xmasTree, pulse, sound, renderer, lightCanvas, props, treads, act: () => (wantAct = true), become,
  get player() { return player; }, get near() { return near; }, get clock() { return clock; }, get pixelRatio() { return pixelRatio; },
};
