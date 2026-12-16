// Stills of the town for the making-of and the link preview: node tests/stills.mjs (dev server running).
// Writes og.png, world_desktop.png, world_phone.png and lightmap.png to runs/j4/shots/;
// python -m pipeline.j4_makingof then compresses them into web/public/.
import { chromium } from 'playwright-core';
import { homedir } from 'node:os';
import { writeFileSync } from 'node:fs';
const OUT = new URL('../../runs/j4/shots/', import.meta.url).pathname;
const browser = await chromium.launch({ executablePath: process.env.CHROME || `${homedir()}/.cache/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell`, args: ['--no-sandbox', '--enable-unsafe-swiftshader', '--use-angle=swiftshader'] });
const place = `(() => { const w = window.__world; const P = { librarian: [-0.9, 2.1, 'front'], keeper: [-2.6, 1.3, 'side'], shepherdess: [1.9, 1.5, 'left'], cook: [0.7, 0.9, 'front'] };
  for (const h of w.heroes) { const p = P[h.slug]; h.x = p[0]; h.z = p[1]; h.brain.wait = 999; h.brain.bored = 999; h.face(p[2]); h.show(h.data.views[h.view()].idle); } })()`;
try {
  for (const [name, vp, q] of [['og', { width: 1200, height: 630 }, 'shot=1&lit=1'], ['world_desktop', { width: 1440, height: 810 }, 'shot=1&lit=1'], ['world_phone', { width: 390, height: 780 }, 'shot=1&lit=1&q=low']]) {
    const phone = name === 'world_phone';
    const page = await browser.newPage({ viewport: vp, hasTouch: phone, isMobile: phone, deviceScaleFactor: phone ? 2 : 1 });
    page.on('pageerror', (e) => console.log('pageerror', String(e).slice(0, 300)));
    await page.goto(`${process.env.WORLD_URL || 'http://127.0.0.1:5173/'}?manual=1&${q}`);
    await page.waitForFunction(() => window.__world?.heroes.length === 4, null, { timeout: 120000 });
    await page.evaluate((place) => { (0, eval)(place); for (let i = 0; i < 90; i++) window.__world.step(1 / 30); }, place);
    if (name === 'og') await page.addStyleTag({ content: '#hint, #about, #mute, #keys, #count, #by { display: none !important; }' });
    await page.screenshot({ type: 'jpeg', timeout: 300000 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${OUT}${name}.png`, type: 'png', timeout: 300000 });
    if (name === 'og') writeFileSync(`${OUT}lightmap.png`, Buffer.from((await page.evaluate(() => window.__world.lightCanvas.toDataURL('image/png'))).split(',')[1], 'base64'));
    console.log('shot', name);
    await page.close();
  }
} finally { await browser.close(); }
