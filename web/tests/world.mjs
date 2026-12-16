// Drives the world in a headless browser: node tests/world.mjs  (the dev server must be running)
// Checks that it loads without an error, that keys and a thumb move the hero, that the action
// reaches the lanterns, that E takes over the hero next to you, and saves screenshots.
import { chromium } from 'playwright-core';
import { mkdirSync } from 'node:fs';
import { homedir } from 'node:os';

const OUT = new URL('../../runs/j3/shots/', import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const URL_ = process.env.WORLD_URL || 'http://127.0.0.1:5173/';
const browser = await chromium.launch({
  executablePath: process.env.CHROME || `${homedir()}/.cache/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell`,
  args: ['--no-sandbox', '--enable-unsafe-swiftshader', '--use-angle=swiftshader', '--autoplay-policy=no-user-gesture-required'],
});
const results = [];
const check = (name, ok, detail = '') => { results.push({ name, ok }); console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${detail}`); };
const state = (page) => page.evaluate(() => { const w = window.__world, p = w.player; return { slug: p.slug, x: p.x, z: p.z, dir: p.dir, frame: p.frame, moving: p.moving, hop: p.hop, near: w.near?.slug ?? null, clock: w.clock, swing: Math.max(...w.lanterns.map((l) => Math.abs(l.swing.value))), sound: w.sound.ctx?.state ?? 'none' }; });
const wait = (page, ms) => page.waitForTimeout(ms);
// The headless browser draws a few pictures a second and the world's clock follows the pictures:
// a check that waits a fixed time on the wall measures the machine. These wait for the thing itself.
// The opening line, its veil, then the hero written from its sentence: wait until it stands there.
const arrived = async (page) => { await page.waitForFunction(() => window.__world.player.mesh.visible && !document.querySelector('#veil.on'), null, { timeout: 120000 }); await wait(page, 3500); };
// Stand next to another hero (not `skip`), everyone standing still. The two others are sent to
// the far side of the square: one of them wandering between the lens and the player steps
// aside, the name tag followed it and a click on the tag never found it still.
const meet = (page, skip) => page.evaluate((skip) => {
  const w = window.__world, others = w.heroes.filter((h) => h !== w.player), o = others.find((h) => h.slug !== skip);
  let i = 0;
  for (const h of others) { h.brain.wait = 99; h.brain.side = 0; if (h !== o) { h.x = (o.x > 0 ? -7 : 6) + 1.2 * i++; h.z = 3.6; } }
  w.player.x = o.x - 0.9; w.player.z = o.z;
}, skip);
const until = async (page, test, ms = 20000) => { const t0 = Date.now(); let s; do { s = await state(page); if (test(s)) break; await wait(page, 120); } while (Date.now() - t0 < ms); return s; };

// ---- desktop
{
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.goto(URL_);
  await page.waitForFunction(() => window.__world?.heroes.length === 4 && document.getElementById('loader').classList.contains('off'), null, { timeout: 60000 });
  await arrived(page);
  await page.screenshot({ path: `${OUT}t_intro.png` });
  const s0 = await state(page);
  check('loads without an error', errors.length === 0, errors.join(' | '));
  check('the sentence is typed in the field', (await page.textContent('#sentence')).length > 10);

  await page.keyboard.down('KeyD'); await wait(page, 1500); const s1 = await state(page);
  await page.screenshot({ path: `${OUT}t_walk_right.png` });
  await page.keyboard.up('KeyD');
  check('D walks right', s1.x > s0.x + 0.3 && s1.dir === 'side' && s1.moving, `x ${s0.x.toFixed(2)} -> ${s1.x.toFixed(2)}`);
  check('sound starts on the first key', s1.sound === 'running', s1.sound);
  await page.keyboard.down('ArrowUp'); await wait(page, 1000); const s2 = await state(page); await page.keyboard.up('ArrowUp');
  check('Up walks away from the camera', s2.z < s1.z - 0.2 && s2.dir === 'back', `z ${s1.z.toFixed(2)} -> ${s2.z.toFixed(2)}`);
  await page.keyboard.down('KeyA'); await wait(page, 600); const s3 = await state(page); await page.keyboard.up('KeyA');
  check('A walks left, mirrored', s3.x < s2.x - 0.1 && s3.dir === 'left');
  const s4 = await until(page, (s) => !s.moving && s.frame === 12);
  check('standing still shows the standing pose', !s4.moving && s4.frame === 12, `frame ${s4.frame}`);

  await page.evaluate(() => { const p = window.__world.player; p.x = -2; p.z = -2.6; }); // under the strings of lanterns
  await wait(page, 400);
  await page.keyboard.press('Space');
  // the hop lasts 0.42 s of the world's time: read it as soon as it starts, however slow the frames are
  await page.waitForFunction(() => window.__world.player.hop >= 0, null, { timeout: 4000, polling: 16 }).catch(() => {});
  const s5 = await state(page);
  await page.screenshot({ path: `${OUT}t_action.png` });
  check('Space makes the hero hop', s5.hop >= 0, `hop ${s5.hop}`);
  await wait(page, 900);
  const s6 = await state(page);
  check('the burst swings the lanterns', s6.swing > 0.02, `largest swing ${s6.swing.toFixed(3)} rad`);
  const lit = await page.evaluate(() => window.__world.toLight.filter((e) => e.lit).length);
  check('the burst lights a lantern on the ground', lit >= 1 && (await page.textContent('#count')).includes('lanterns lit'), `${lit} lit`);

  // walk up to another hero and take over
  await meet(page);
  await wait(page, 500);
  const s7 = await state(page);
  await page.screenshot({ path: `${OUT}t_near.png` });
  check('a hero close by can be taken over', s7.near !== null && (await page.locator('#tag.on').count()) === 1, `near ${s7.near}`);
  await page.locator('#tag').click(); await wait(page, 1800);
  const s8 = await state(page);
  check('clicking the name tag plays the other hero', s8.slug === s7.near, `${s7.slug} -> ${s8.slug}`);
  await meet(page, 'shepherdess');
  await wait(page, 500);
  const before = await state(page);
  await page.keyboard.press('KeyE'); await wait(page, 1500);
  check('E plays the other hero', (await state(page)).slug === before.near, `${before.slug} -> ${before.near}`);
  check('the field shows the new sentence', (await page.textContent('#sentence')).length > 10 && (await page.textContent('#name')).length > 2);
  await page.click('#field'); await wait(page, 200);
  await page.screenshot({ path: `${OUT}t_roster.png` });
  check('the field opens the list of heroes', (await page.locator('#roster.open button').count()) === 4);
  await page.locator('#roster button').nth(0).click(); await wait(page, 1500);
  const s9 = await state(page);
  check('choosing a sentence plays that hero', s9.slug === 'shepherdess', s9.slug);
  await page.close();
}

// ---- phone
{
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.goto(URL_);
  await page.waitForFunction(() => window.__world?.heroes.length === 4 && document.getElementById('loader').classList.contains('off'), null, { timeout: 60000 });
  await arrived(page);
  const s0 = await state(page);
  const cdp = await context.newCDPSession(page);
  const touch = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y, id: 1 }] });
  await touch('touchStart', 120, 620); await touch('touchMove', 170, 620);
  const s1 = await until(page, (s) => s.x > s0.x + 0.3);
  await page.screenshot({ path: `${OUT}t_phone_walk.png` });
  await touch('touchEnd', 170, 620); await wait(page, 300);
  check('phone: loads without an error', errors.length === 0, errors.join(' | '));
  check('phone: dragging a thumb walks', s1.x > s0.x + 0.3, `x ${s0.x.toFixed(2)} -> ${s1.x.toFixed(2)}`);
  await page.tap('#act');
  const s2 = await until(page, (s) => s.hop >= 0, 8000);
  await page.screenshot({ path: `${OUT}t_phone_action.png` });
  check('phone: the action button works', s2.hop >= 0);
  check('phone: touch controls are shown', await page.locator('#act').isVisible());
  await meet(page);
  await wait(page, 3000); // the camera has to settle on the new spot before the tag is read
  const s3 = await state(page);
  const spot = await page.evaluate(() => { const r = document.getElementById('tag').getBoundingClientRect(); return [r.left + r.width / 2, r.bottom + 40]; });
  await page.touchscreen.tap(spot[0], spot[1]); await wait(page, 1500);
  check('phone: tapping the hero next to you plays it', (await state(page)).slug === s3.near, `${s3.slug} -> ${s3.near}`);
  await page.screenshot({ path: `${OUT}t_phone_swap.png` });
  await context.close();
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
