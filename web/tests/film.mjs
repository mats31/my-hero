// The short film for the post, about 45 s at 1920 x 1080: node tests/film.mjs [scene ...]
// FILM_FORMAT=tall node tests/film.mjs films the upright cut, about 28 s at 1080 x 1920, without the pipeline cards.
// (dev server running). Result first, then the pipeline, then the ending.
//
// Everything is stepped by hand, 1/30 s at a time, because this machine's headless browser
// draws on the processor: the town with ?manual=1, the interface's CSS transitions through
// the Web Animations API, the pipeline cards with their own seek(t) (film/cards.html).
// Random numbers are seeded, so a scene filmed twice is the same scene.
//
// The sound is the page's own (src/world/audio.js), rendered offline: while a scene is
// filmed, every note the town asks for is noted with its time on the world's clock; at the
// end the notes of the stretches kept in the edit are replayed, at their place in the film,
// into an OfflineAudioContext together with the wind and the music box.
//
// FILM_LINE="my-site.example" node tests/film.mjs finale   puts the site's address under the closing title
// (only that scene is filmed again; the edit and the sound are rewritten every time).
//
// Frames go to runs/j4/film/<scene>/, the edit list and the sound to runs/j4/film/, and
// python -m pipeline.j4_film assembles runs/j4/film.mp4 from them.
import { chromium } from 'playwright-core';
import { mkdirSync, rmSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { homedir } from 'node:os';

const BASE = (process.env.WORLD_URL || 'http://127.0.0.1:5173/').replace(/\/$/, '');
// FILM_FORMAT=tall films the upright cut (1080 x 1920, for a phone held upright): the same scenes
// in the page's own upright layout, without the pipeline cards, which are drawn for a wide screen.
const TALL = process.env.FILM_FORMAT === 'tall';
const OUT = new URL(TALL ? '../../runs/j4/film_tall/' : '../../runs/j4/film/', import.meta.url).pathname;
const FPS = 30, W = TALL ? 1080 : 1920, H = TALL ? 1920 : 1080;
// FILM_PROBE=1 keeps one picture in fifteen: a quick look at a scene before filming it in full
const PROBE = process.env.FILM_PROBE ? 15 : 1;
const only = process.argv.slice(2);
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({
  executablePath: process.env.CHROME || `${homedir()}/.cache/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell`,
  args: ['--no-sandbox', '--enable-unsafe-swiftshader', '--use-angle=swiftshader'],
});
// The town is filmed as a 1280 x 720 window at 1.5 pixels per pixel: the picture is 1920 x 1080 and
// the interface (the sentence above all) is half as big again, readable on a phone. The cards are drawn for 1920 x 1080.
const context = await browser.newContext({ viewport: { width: W / 1.5, height: H / 1.5 }, deviceScaleFactor: 1.5 });
const cardContext = await browser.newContext({ viewport: { width: W, height: H } });
// the same "random" town every time
await context.addInitScript(() => { let a = 20261216; Math.random = () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; });

// What the film adds on top of the page, and what it hides (the controls' hint, two buttons).
const FILM_CSS = `
  #hint, #about, #mute, #keys, #by, .far { display: none !important; }
  #filmtitle { position: fixed; left: 64px; bottom: 56px; z-index: 9; color: #fff3dc; opacity: 0; transform: translateY(10px); transition: opacity 0.45s, transform 0.6s; text-shadow: 0 2px 18px rgba(20, 8, 40, 0.95), 0 0 4px rgba(20, 8, 40, 0.8); pointer-events: none; }
  #filmtitle.on { opacity: 1; transform: none; }
  #filmtitle b { display: block; font: italic 600 70px/1.05 Georgia, 'DejaVu Serif', serif; }
  #filmtitle span { display: block; margin-top: 9px; font: 600 31px/1.2 ui-rounded, 'Segoe UI', system-ui, sans-serif; color: #ffd391; }
  #filmtitle::before { content: ''; position: absolute; inset: -60px -170px -80px -110px; z-index: -1; background: radial-gradient(closest-side, rgba(22, 10, 44, 0.62), rgba(22, 10, 44, 0)); }
  #filmtitle.end { left: 0; right: 0; bottom: 37%; text-align: center; }
  #filmnote { position: fixed; left: 50%; bottom: 26px; transform: translateX(-50%); z-index: 9; padding: 9px 22px; border-radius: 999px; white-space: nowrap; font: 600 30px/1.2 ui-rounded, 'Segoe UI', system-ui, sans-serif; color: #fff3dc; background: rgba(22, 14, 44, 0.72); border: 1px solid rgba(255, 214, 150, 0.3); pointer-events: none; }
  #count { bottom: 92px !important; }
  #count.done { display: none !important; } /* "again · how it was made": links, of no use in a film, and they sat under the title */
`;

// The upright cut: titles and notes centred and sized for a narrow picture, kept out of the top and
// bottom of the frame, where a phone app lays its own buttons over a full-screen video.
const TALL_CSS = `
  #filmtitle { left: 0; right: 0; text-align: center; }
  #filmtitle b { font-size: 58px; }
  #filmtitle span { font-size: 26px; padding: 0 60px; }
  #filmtitle::before { inset: -50px 20px -60px 20px; }
  #filmtitle.end { bottom: 44%; }
  #filmnote { bottom: 372px; white-space: normal; width: 470px; text-align: center; font-size: 21px; border-radius: 20px; padding: 9px 18px; }
  #count { bottom: 318px !important; left: 50% !important; transform: translateX(-50%); font-size: 17px !important; padding: 8px 17px !important; }
  #top { top: 150px !important; }
  #filmtitle { bottom: 322px; }
`;

async function open(query, opening) {
  const page = await context.newPage();
  page.on('pageerror', (e) => console.log('page error', String(e).slice(0, 300)));
  // xmas=1: the tree, the snow and the footprints whatever the day; say=0: without the opening line and its veil
  await page.goto(`${BASE}/?manual=1&xmas=1&${opening ? '' : 'say=0&'}${query}`);
  await page.waitForFunction(() => window.__world?.heroes.length === 4, null, { timeout: 180000 });
  await page.addStyleTag({ content: FILM_CSS + (TALL ? TALL_CSS : '') });
  await page.evaluate(() => {
    const w = window.__world;
    document.body.insertAdjacentHTML('beforeend', '<div id="filmtitle"><b></b><span></span></div>');
    // said on screen while the site is played: nothing here is generated live
    window.note = (text) => { document.getElementById('filmnote')?.remove(); if (text) document.body.insertAdjacentHTML('beforeend', `<div id="filmnote">${text}</div>`); };
    // a context that is never played: it only lets the town's sound code run, on the world's clock
    const real = new OfflineAudioContext(2, 44100, 44100);
    const fake = new Proxy(real, { get(t, k) { if (k === 'currentTime') return w.clock; if (k === 'state') return 'running'; const v = t[k]; return typeof v === 'function' ? v.bind(t) : v; } });
    window.AudioContext = function () { return fake; };
    w.sound.start();
    window.__notes = [];
    for (const m of ['tone', 'hiss']) { const f = w.sound[m].bind(w.sound); w.sound[m] = (...a) => { window.__notes.push([m, ...a]); return f(...a); }; }
    w.sound.tick = () => {}; // the music box is laid over the whole film afterwards
    // helpers for the scenes
    window.put = (slug, x, z, dir = 'front') => { const h = w.heroes.find((o) => o.slug === slug); h.x = x; h.z = z; h.brain.wait = 99; h.face(dir); h.show(h.data.views[h.view()].idle); };
    // the paper lanterns already lit when the scene opens, by their place in the town's list, and the strings of lanterns in proportion
    window.lit = (list) => { list.forEach((i) => { w.toLight[i].lit = true; w.toLight[i].level = 1; }); w.lanterns.forEach((l, i) => { l.lit = i < Math.round((w.lanterns.length * list.length) / w.toLight.length); }); const b = document.querySelector('#count b'); if (b) b.textContent = list.length; };
    window.title = (big, small, cls = '') => { const el = document.getElementById('filmtitle'); el.className = cls; if (big !== null) { el.firstChild.textContent = big; el.lastChild.textContent = small; requestAnimationFrame(() => el.classList.add('on')); } };
  });
  return page;
}

// A scene: { name, query, setup, beats: [[seconds, code to run when the beat starts]], keep: [from, to] in seconds }
async function film(scene) {
  const dir = `${OUT}${scene.name}/`;
  rmSync(dir, { recursive: true, force: true }); mkdirSync(dir, { recursive: true });
  const page = scene.cards ? await cardContext.newPage() : await open(scene.query, scene.opening);
  if (scene.note) await page.evaluate((t) => window.note(t), scene.note);
  let n = 0;
  if (scene.cards) {
    await page.goto(`${BASE}/film/cards.html`);
    await page.waitForFunction(() => window.ready, null, { timeout: 120000 });
    const total = Math.round((await page.evaluate(() => window.DURATION)) * FPS);
    for (; n < total; n++) {
      await page.evaluate((t) => window.seek(t), n / FPS);
      await page.screenshot({ path: `${dir}${String(n).padStart(4, '0')}.jpg`, quality: 93, type: 'jpeg' });
    }
    writeFileSync(`${OUT}${scene.name}.json`, JSON.stringify({ frames: n, clock0: 0, notes: [] }));
  } else {
    if (scene.setup) await page.evaluate(scene.setup);
    // let the evening's colour settle on the lanterns already lit before the first picture
    if (scene.warm) await page.evaluate((n) => { for (let i = 0; i < n; i++) window.__world.step(1 / 30); }, Math.round(scene.warm * FPS));
    const clock0 = await page.evaluate(() => window.__world.clock);
    for (const [seconds, run] of scene.beats) {
      if (run) await page.evaluate(run);
      for (let i = 0; i < Math.round(seconds * FPS); i++, n++) {
        await page.evaluate((ms) => {
          window.__world.step(ms / 1000);
          // the interface's own transitions, one film frame at a time (the flying letters are already on the world's clock)
          for (const a of document.getAnimations()) {
            if (a.effect?.target?.closest?.('#fly, #say')) continue; // those two follow the world's clock themselves
            if (a.__film === undefined) { a.pause(); a.__film = 0; } else a.__film += ms;
            a.currentTime = a.__film;
          }
        }, 1000 / FPS);
        if (n % PROBE === 0) await page.screenshot({ path: `${dir}${String(n).padStart(4, '0')}.jpg`, quality: 93, type: 'jpeg', timeout: 300000 });
      }
    }
    writeFileSync(`${OUT}${scene.name}.json`, JSON.stringify({ frames: n, clock0, notes: await page.evaluate(() => window.__notes) }));
  }
  console.log(`${scene.name}: ${n} frames`);
  await page.close();
}

const STAND = `window.__world.stick.x = window.__world.stick.y = 0; window.__world.keys.clear();`;
const RECORDED = 'The site, recorded. Its four heroes were made ahead, not live';
const SCENES = [
  { // the result, at once: the town lit, a hero running through it
    name: 'hook', query: 'shot=1&lit=1&hero=shepherdess&x=-5.6&z=1.9&dir=side', keep: [0.2, 2.9],
    setup: `put('keeper', -3.4, 1.15, 'front'); put('librarian', 1.5, 1.25, 'left'); put('cook', 2.6, 0.9, 'front');`,
    beats: [[0.5, `title('Type a hero, play it', 'four heroes, each made from one sentence')`], [2.6, `window.__world.stick.x = 1;`]],
  },
  { // the sentence types itself, its letters fly down, the hero is there; he acts and lights a lantern
    // (with the page's opening: the line over the dark veil, which then dissolves into lights: 3.45 s before the sentence)
    name: 'intro', query: 'hero=librarian', opening: true, keep: [0.3, 9.45], note: RECORDED,
    setup: `put('keeper', -4.4, -0.6); put('shepherdess', 3.6, -0.9); put('cook', -1.0, -2.9);`,
    beats: [[6.2, ''], [0.9, `window.__world.stick.x = 1; window.__world.stick.y = 0.1;`], [2.4, STAND + `window.__world.act();`]],
  },
  { // take over the hero next to you: her sentence rises to the field; her cloud
    name: 'swap', query: 'shot=1&hero=librarian&x=3.0&z=0.9&dir=side', keep: [0.1, 5.1], warm: 2.5, note: RECORDED,
    setup: `lit([5]); put('shepherdess', 4.0, 0.75, 'left'); put('keeper', -2.0, 1.5); put('cook', 1.7, -0.4);`,
    beats: [[0.3, ''], [1.7, `window.__world.become(window.__world.near);`], [0.35, `window.__world.stick.x = 1; window.__world.stick.y = 0.25;`], [3.0, STAND + `window.__world.act();`]],
  },
  { // the keeper's gulls
    name: 'gulls', query: 'shot=1&hero=keeper&x=-3.6&z=1.6', keep: [0.75, 2.75], warm: 2.5, note: RECORDED,
    setup: `lit([5, 4, 3]); put('librarian', -5.6, 0.6, 'side'); put('cook', -1.4, 0.4, 'left'); put('shepherdess', 4.6, 1.0);`,
    beats: [[0.2, ''], [2.8, `window.__world.act();`]],
  },
  { // the cook's pumpkins and loaves
    name: 'pumpkins', query: 'shot=1&hero=cook&x=1.9&z=2.4', keep: [0.1, 1.8], warm: 2.5, note: RECORDED,
    setup: `lit([5, 4, 3, 0, 2]); put('librarian', 0.2, 1.3, 'side'); put('shepherdess', 4.0, 1.6, 'left'); put('keeper', -2.6, 2.0, 'side');`,
    beats: [[0.15, ''], [1.9, `window.__world.act();`]],
  },
  { name: 'cards', cards: true },
  { // the ninth lantern: the camera draws back, paper lanterns rise, then the title
    // (the fox stands in front of the Christmas tree, which lights up with the last lantern)
    name: 'finale', query: 'shot=1&hero=librarian&x=-1.9&z=0.6', keep: [0.15, 7.4], warm: 2.5,
    setup: `lit([1, 2, 3, 4, 5, 6, 7, 8]); put('keeper', -4.6, 0.2, 'side'); put('shepherdess', 2.6, 0.2, 'left'); put('cook', 1.6, -0.2);`,
    beats: [[0.3, ''], [5.2, `window.__world.act();`], [2.1, `const f = document.getElementById('fin'); f.style.transition = 'none'; f.classList.remove('on'); document.getElementById('count').style.opacity = 0; title('Type a hero, play it', ${JSON.stringify(process.env.FILM_LINE || 'four ready-made heroes to play in your browser')}, 'end')`]],
  },
];

const PLAYED = SCENES.filter((s) => !(TALL && s.cards));
for (const scene of PLAYED) if (!only.length || only.includes(scene.name)) await film(scene);
if (PROBE > 1) { await browser.close(); process.exit(0); } // a look only: no edit, no sound

// The edit: which frames of which scene, in order; and the sound for exactly those stretches.
const edit = [], notes = [];
let at = 0;
for (const scene of PLAYED) {
  if (!existsSync(`${OUT}${scene.name}.json`)) { console.log(`no frames yet for ${scene.name}: the edit is not written`); await browser.close(); process.exit(0); }
  const meta = JSON.parse(readFileSync(`${OUT}${scene.name}.json`, 'utf8'));
  const from = Math.round((scene.keep?.[0] ?? 0) * FPS), to = Math.min(meta.frames, Math.round((scene.keep?.[1] ?? 1e9) * FPS));
  edit.push({ scene: scene.name, from, to });
  const t0 = meta.clock0 + from / FPS, t1 = meta.clock0 + to / FPS;
  for (const [m, ...a] of meta.notes) {
    const i = m === 'tone' ? 1 : 0; // tone(freq, when, options), hiss(when, options)
    if (a[i] >= t0 && a[i] < t1) { a[i] = at + (a[i] - t0); notes.push([m, ...a]); }
  }
  // a soft pair of notes as each pipeline card comes in
  if (scene.cards) for (const [i, t] of [0, 2.9, 5.6, 9.8, 12.8].entries()) {
    notes.push(['tone', [293.66, 329.63, 369.99, 440.0, 493.88][i] * 2, at + t + 0.05, { gain: 0.05, decay: 1.6, type: 'triangle', echo: 0.7 }]);
    notes.push(['tone', [440.0, 493.88, 587.33, 659.25, 739.99][i] * 2, at + t + 0.17, { gain: 0.035, decay: 1.8, echo: 0.7 }]);
  }
  at += (to - from) / FPS;
}
writeFileSync(`${OUT}edit.json`, JSON.stringify({ fps: FPS, seconds: at, edit }, null, 1));

const page = await cardContext.newPage();
await page.goto(`${BASE}/film/cards.html`);
const wav = await page.evaluate(async ([notes, seconds]) => {
  const { Sound } = await import('/src/world/audio.js');
  const rate = 44100, off = new OfflineAudioContext(2, Math.ceil(rate * (seconds + 1.5)), rate);
  let now = 0;
  const fake = new Proxy(off, { get(t, k) { if (k === 'currentTime') return now; if (k === 'state') return 'running'; const v = t[k]; return typeof v === 'function' ? v.bind(t) : v; } });
  window.AudioContext = function () { return fake; };
  const s = new Sound();
  s.start();
  for (now = 0; now < seconds - 2.5; now += 1 / 30) s.tick(); // wind is already running; the music box and the crickets
  for (const [m, ...a] of notes) s[m](...a);
  const buf = await off.startRendering(), n = buf.length, L = buf.getChannelData(0), R = buf.getChannelData(1);
  const bytes = new DataView(new ArrayBuffer(44 + n * 4)), text = (o, str) => [...str].forEach((c, i) => bytes.setUint8(o + i, c.charCodeAt(0)));
  text(0, 'RIFF'); bytes.setUint32(4, 36 + n * 4, true); text(8, 'WAVEfmt '); bytes.setUint32(16, 16, true); bytes.setUint16(20, 1, true); bytes.setUint16(22, 2, true);
  bytes.setUint32(24, rate, true); bytes.setUint32(28, rate * 4, true); bytes.setUint16(32, 4, true); bytes.setUint16(34, 16, true); text(36, 'data'); bytes.setUint32(40, n * 4, true);
  for (let i = 0; i < n; i++) { bytes.setInt16(44 + i * 4, Math.max(-1, Math.min(1, L[i])) * 32767, true); bytes.setInt16(46 + i * 4, Math.max(-1, Math.min(1, R[i])) * 32767, true); }
  let bin = ''; const u8 = new Uint8Array(bytes.buffer);
  for (let i = 0; i < u8.length; i += 0x8000) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
  return btoa(bin);
}, [notes, at]);
writeFileSync(`${OUT}sound.wav`, Buffer.from(wav, 'base64'));
console.log(`edit: ${at.toFixed(1)} s, ${notes.length} notes; sound written`);
await browser.close();
