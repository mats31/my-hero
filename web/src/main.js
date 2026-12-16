// J0 test scene: one hero sprite walking in four directions on a plane in three.js.
// Controls: arrow keys or WASD / ZQSD, or touch a side of the screen.
// URL parameters:
//   ?hero=<folder in /heroes>   hero to load (walk_side, walk_front, walk_back atlases)
//   &anim=<atlas name>          load a single atlas instead, shown as the side view
//   &auto=1 | square            walk right for ever, or walk a square
//   &speed=<units per second>   override the measured ground speed
//   &pose=<view>&frame=<n>      freeze one frame of one view (side, left, front, back) for a still

import * as THREE from 'three';

const params = new URLSearchParams(location.search);
const HERO = params.get('hero') ?? 'keeper';
const ANIM = params.get('anim');
const AUTO = params.get('auto');
const POSE = params.get('pose');
const HERO_HEIGHT = 1.7; // world units

const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x1b1826);
scene.fog = new THREE.Fog(0x1b1826, 9, 26);

const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);
const CAM_OFFSET = new THREE.Vector3(0, 2.3, 7.2);

// Ground: a cobbled pattern drawn on a canvas, so the floor visibly scrolls under the feet.
function groundTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 512;
  const g = c.getContext('2d');
  g.fillStyle = '#3a3446';
  g.fillRect(0, 0, 512, 512);
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const rows = 8;
  for (let r = 0; r < rows; r++) {
    const offset = (r % 2) * 32;
    for (let x = -64; x < 512; x += 64) {
      const l = 44 + rnd() * 16;
      g.fillStyle = `hsl(${255 + rnd() * 20}, 14%, ${l * 0.62}%)`;
      g.beginPath();
      g.roundRect(x + offset + 3, r * 64 + 3, 58, 58, 9);
      g.fill();
    }
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(40, 40);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

const ground = new THREE.Mesh(
  new THREE.PlaneGeometry(80, 80),
  new THREE.MeshBasicMaterial({ map: groundTexture() }),
);
ground.rotation.x = -Math.PI / 2;
scene.add(ground);

// Soft contact shadow under the feet.
function shadowTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  const grad = g.createRadialGradient(64, 64, 4, 64, 64, 62);
  grad.addColorStop(0, 'rgba(0,0,0,0.55)');
  grad.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}
const shadow = new THREE.Mesh(
  new THREE.PlaneGeometry(1.15, 0.42),
  new THREE.MeshBasicMaterial({ map: shadowTexture(), transparent: true, depthWrite: false }),
);
shadow.rotation.x = -Math.PI / 2;
shadow.position.y = 0.01;
scene.add(shadow);

const hud = document.getElementById('hud');
const hero = new THREE.Group();
scene.add(hero);

// One textured plane per view. All views share the same clock: the pipeline cuts every
// direction on the motion template's timing, so frame n is the same moment of the stride
// from every side and the hero can turn mid-step.
const views = {};
let speed = Number(params.get('speed') ?? 1.25);

async function loadView(name, file) {
  const base = `/heroes/${HERO}/`;
  const res = await fetch(`${base}${file}.json`);
  if (!res.ok) return;
  let atlas;
  try {
    atlas = await res.json();
  } catch {
    return; // a dev server answers a missing file with the HTML page
  }
  const texture = await new THREE.TextureLoader().loadAsync(base + atlas.image);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.generateMipmaps = false;
  texture.minFilter = THREE.LinearFilter;
  // Pixel art must be enlarged without smoothing.
  texture.magFilter = atlas.pixelated ? THREE.NearestFilter : THREE.LinearFilter;
  texture.repeat.set(atlas.cell.w / atlas.sheet.w, atlas.cell.h / atlas.sheet.h);
  const mesh = new THREE.Mesh(
    new THREE.PlaneGeometry(HERO_HEIGHT * (atlas.cell.w / atlas.cell.h), HERO_HEIGHT),
    new THREE.MeshBasicMaterial({ map: texture, transparent: true, alphaTest: 0.02, side: THREE.DoubleSide }),
  );
  // Put the feet line of the atlas on the ground.
  mesh.position.y = HERO_HEIGHT * (atlas.anchor.y - 0.5);
  mesh.visible = false;
  hero.add(mesh);
  // Sideways, the hero stands on its feet, not on the middle of its box (a spoon held out to
  // one side widens the box): without this it jumps sideways when it turns.
  const offsetX = HERO_HEIGHT * (atlas.cell.w / atlas.cell.h) * (0.5 - (atlas.anchor.x ?? 0.5));
  views[name] = { atlas, texture, mesh, offsetX };
}

async function loadHero() {
  if (ANIM) await loadView('side', ANIM);
  else await Promise.all(['side', 'front', 'back'].map((v) => loadView(v, `walk_${v}`)));
  // The ground speed is measured on the side view, where a planted foot can be tracked.
  // The walk is the same stride from every side, so the other views reuse it.
  const side = views.side?.atlas;
  if (!params.has('speed') && side?.groundSpeed) speed = side.groundSpeed * HERO_HEIGHT;
}

function show(name, frame, mirror) {
  const view = views[name] ?? views.side;
  for (const v of Object.values(views)) v.mesh.visible = v === view;
  const f = view.atlas.frames[frame % view.atlas.frameCount];
  view.texture.offset.set(f.x / view.atlas.sheet.w, 1 - (f.y + f.h) / view.atlas.sheet.h);
  view.mesh.scale.x = mirror ? -1 : 1;
  view.mesh.position.x = mirror ? -view.offsetX : view.offsetX;
}

// Input
const keys = new Set();
addEventListener('keydown', (e) => keys.add(e.key.toLowerCase()));
addEventListener('keyup', (e) => keys.delete(e.key.toLowerCase()));
let touch = { x: 0, z: 0 };
const onTouch = (e) => {
  touch = { x: 0, z: 0 };
  if (e.touches.length) {
    // The screen is split into four triangles that meet at its centre.
    const dx = e.touches[0].clientX / innerWidth - 0.5;
    const dy = e.touches[0].clientY / innerHeight - 0.5;
    if (Math.abs(dx) > Math.abs(dy)) touch.x = Math.sign(dx);
    else touch.z = Math.sign(dy);
  }
  e.preventDefault();
};
for (const type of ['touchstart', 'touchmove', 'touchend', 'touchcancel']) {
  renderer.domElement.addEventListener(type, onTouch, { passive: false });
}

const SQUARE = [[1, 0], [0, 1], [-1, 0], [0, -1]];
function direction(time) {
  if (AUTO === '1') return { x: 1, z: 0 };
  if (AUTO === 'square') {
    const [x, z] = SQUARE[Math.floor(time / 2) % 4];
    return { x, z };
  }
  let x = touch.x;
  let z = touch.z;
  if (keys.has('arrowright') || keys.has('d')) x += 1;
  if (keys.has('arrowleft') || keys.has('a') || keys.has('q')) x -= 1;
  if (keys.has('arrowdown') || keys.has('s')) z += 1;
  if (keys.has('arrowup') || keys.has('w') || keys.has('z')) z -= 1;
  return { x: Math.sign(x), z: Math.sign(z) };
}

function resize() {
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
}
addEventListener('resize', resize);
resize();

const clock = new THREE.Clock();
let walkTime = 0;
let facing = 'side'; // side (right), left, front (towards the camera), back

function tick() {
  const dt = Math.min(clock.getDelta(), 0.05);
  const side = views.side;
  if (side) {
    const fps = side.atlas.fps;
    if (POSE) {
      facing = POSE;
      walkTime = Number(params.get('frame') ?? 0) / fps;
    } else {
      const dir = direction(clock.elapsedTime);
      if (dir.x !== 0 || dir.z !== 0) {
        // Sideways wins on a diagonal: the profile is the most readable walk.
        facing = dir.x > 0 ? 'side' : dir.x < 0 ? 'left' : dir.z > 0 ? 'front' : 'back';
        const len = Math.hypot(dir.x, dir.z);
        walkTime += dt;
        hero.position.x += (dir.x / len) * speed * dt;
        hero.position.z += (dir.z / len) * speed * dt;
      }
    }
    // The side clip faces right; walking left is the same sprite mirrored.
    show(facing === 'left' ? 'side' : facing, Math.floor(walkTime * fps), facing === 'left');
    shadow.position.set(hero.position.x, 0.01, hero.position.z);
    camera.position.lerp(hero.position.clone().add(CAM_OFFSET), 1 - Math.exp(-dt * 5));
    camera.lookAt(camera.position.x, 0.95, camera.position.z - CAM_OFFSET.z);
    hud.textContent = `${HERO} · ${side.atlas.frameCount} frames @ ${fps} fps · arrows or WASD · touch a side of the screen`;
  }
  renderer.render(scene, camera);
  requestAnimationFrame(tick);
}

camera.position.copy(CAM_OFFSET);
loadHero().then(tick);
