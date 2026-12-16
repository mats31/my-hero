// Films a scripted minute of play, frame by frame: node tests/film_walkthrough.mjs [phone]
// (the J3 walkthroughs; the short film for the post is tests/film.mjs)
// The page is opened with ?manual=1 and stepped 1/30 s at a time, so the film is smooth even
// though this machine's headless browser draws on the processor. Frames go to runs/j3/film/.
import { chromium } from 'playwright-core';
import { mkdirSync, rmSync } from 'node:fs';
import { homedir } from 'node:os';

const phone = process.argv[2] === 'phone';
const OUT = new URL(`../../runs/j3/film/${phone ? 'phone' : 'desktop'}/`, import.meta.url).pathname;
if (!process.env.DRY) { rmSync(OUT, { recursive: true, force: true }); mkdirSync(OUT, { recursive: true }); }
const browser = await chromium.launch({
  executablePath: process.env.CHROME || `${homedir()}/.cache/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell`,
  args: ['--no-sandbox', '--enable-unsafe-swiftshader', '--use-angle=swiftshader'],
});
const context = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, deviceScaleFactor: 1.5, hasTouch: true, isMobile: true } : { viewport: { width: 1280, height: 720 } });
const page = await context.newPage();
page.on('pageerror', (e) => console.log('page error', String(e)));
await page.goto(`${process.env.WORLD_URL || 'http://127.0.0.1:5173/'}?manual=1`);
await page.waitForFunction(() => window.__world?.heroes.length === 4 && document.getElementById('loader').classList.contains('off'), null, { timeout: 60000 });

const SWAP = '(() => { const w = window.__world; if (w.near) w.become(w.near); })()';
// The end of the film: walk to each lantern still dark and light it, then watch the town lit.
const LAST = [...Array(9)].map(() => ({ lantern: true, max: 9 })).concat([[7.0, []]]);
// The script: [seconds, keys held, something to run when the segment starts], or
// { goto: slug, max: seconds } to walk up to another hero (who is told to stay put).
const SCRIPT = [
  [4.2, []],                                   // the sentence types, its letters fly down, the fox appears
  [1.6, ['KeyA']],
  [0.8, ['KeyW']],
  [0.3, []],
  [3.4, [], 'window.__world.act()'],           // the fox's letters; the lanterns near the bench light up
  { goto: 'keeper', max: 16 },
  [0.9, []],
  [2.0, [], SWAP],
  [1.4, ['KeyW']],
  [0.3, []],
  [4.2, [], 'window.__world.act()'],           // the keeper's gulls
  { goto: 'cook', max: 18 },
  [0.8, []],
  [2.0, [], SWAP],
  [1.2, ['KeyS']],
  [0.3, []],
  [3.6, [], 'window.__world.act()'],           // the cook's pumpkins and loaves
  { goto: 'shepherdess', max: 18 },
  [0.8, []],
  [2.0, [], SWAP],
  [1.0, ['KeyS']],
  [0.3, []],
  [4.8, [], 'window.__world.act()'],           // the shepherdess's cloud
  ...LAST,
];
let n = 0;
const FPS = 30;
const DRY = !!process.env.DRY; // rehearse the script without taking pictures
const shoot = async () => {
  await page.evaluate((dt) => window.__world.step(dt), 1 / FPS);
  if (DRY) { n++; return; }
  await page.waitForTimeout(30); // lets the interface's own transitions advance
  await page.screenshot({ path: `${OUT}${String(n++).padStart(4, '0')}.jpg`, quality: 92, type: 'jpeg' });
};
for (const seg of SCRIPT) {
  if (seg.goto || seg.lantern) {
    let reached = true;
    for (let i = 0; i < seg.max * FPS; i++) {
      // steer towards the target like a thumb on the screen; when the distance stops shrinking,
      // something is in the way: go sideways for a moment, the other side next time
      const state = await page.evaluate(([slug, first]) => {
        const w = window.__world, p = w.player;
        if (first) window.__nav = { best: 1e9, since: 0, detour: 0, side: 1 };
        const nav = window.__nav;
        const o = slug ? w.heroes.find((h) => h.slug === slug) : w.toLight.filter((e) => !e.lit).map((e) => ({ x: e.def.x, z: e.def.z })).sort((a, b) => Math.hypot(a.x - p.x, a.z - p.z) - Math.hypot(b.x - p.x, b.z - p.z))[0];
        w.stick.x = w.stick.y = 0;
        if (!o) return 'none';
        if (slug) o.brain.wait = 99;
        const dx = o.x - p.x, dz = o.z - p.z, d = Math.hypot(dx, dz);
        if (d < (slug ? 1.0 : 1.3)) return 'there';
        const ux = dx / d, uz = dz / d;
        if (d < nav.best - 0.03) { nav.best = d; nav.since = 0; } else nav.since++;
        if (nav.detour > 0) { nav.detour--; if (!nav.detour) nav.best = 1e9; w.stick.x = -uz * nav.side * 0.95 + ux * 0.3; w.stick.y = ux * nav.side * 0.95 + uz * 0.3; return 'detour'; }
        if (nav.since > 12) { nav.detour = 30; nav.side = -nav.side; nav.since = 0; return 'detour'; }
        w.stick.x = ux; w.stick.y = uz;
        return 'walking';
      }, [seg.goto, i === 0]);
      if (state === 'none') reached = false;
      if (state === 'there' || state === 'none') break;
      await shoot();
    }
    if (seg.lantern && reached) { // light it
      await page.evaluate(() => { const w = window.__world; w.stick.x = w.stick.y = 0; w.act(); });
      for (let i = 0; i < Math.round(1.3 * FPS); i++) await shoot();
    }
  } else {
    const [seconds, keys, run] = seg;
    if (run) await page.evaluate(run);
    await page.evaluate((k) => { const w = window.__world; w.stick.x = w.stick.y = 0; w.keys.clear(); k.forEach((c) => w.keys.add(c)); }, keys);
    for (let i = 0; i < Math.round(seconds * FPS); i++) await shoot();
  }
  console.log(`${n} frames`, await page.evaluate(() => { const p = window.__world.player; return `${p.slug} ${p.x.toFixed(1)} ${p.z.toFixed(1)} near ${window.__world.near?.slug}, ${window.__world.toLight.filter((e) => e.lit).length} lit`; }));
}
await browser.close();
