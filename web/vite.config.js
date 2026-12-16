import { defineConfig } from 'vite';
import { resolve, join, normalize } from 'node:path';
import { createReadStream, existsSync, statSync } from 'node:fs';

const here = import.meta.dirname;
// The full-size atlases the pipeline writes (runs/viewer/heroes, about 60 MB, not in git) are
// served to the dev viewer only. The site ships the lighter sheets in public/world.
// The film's pipeline cards (film/cards.html, dev only) also read source clips from runs/.
const RUNS = resolve(here, '../runs');
const TYPES = { '.json': 'application/json', '.png': 'image/png', '.webp': 'image/webp', '.jpg': 'image/jpeg', '.mp4': 'video/mp4' };
const serve = (root) => (req, res, next) => {
  const file = normalize(join(root, decodeURIComponent(req.url.split('?')[0])));
  if (!file.startsWith(root) || !existsSync(file) || !statSync(file).isFile()) return next();
  const size = statSync(file).size, range = /bytes=(\d+)-(\d*)/.exec(req.headers.range || '');
  res.setHeader('Content-Type', TYPES[file.slice(file.lastIndexOf('.'))] || 'application/octet-stream');
  res.setHeader('Accept-Ranges', 'bytes');
  if (!range) { res.setHeader('Content-Length', size); return createReadStream(file).pipe(res); }
  const start = +range[1], end = range[2] ? +range[2] : size - 1; // a film is sought in, so ranges are answered
  res.statusCode = 206;
  res.setHeader('Content-Range', `bytes ${start}-${end}/${size}`);
  res.setHeader('Content-Length', end - start + 1);
  createReadStream(file, { start, end }).pipe(res);
};
const devHeroes = {
  name: 'dev-runs',
  configureServer(server) {
    server.middlewares.use('/heroes', serve(join(RUNS, 'viewer', 'heroes')));
    server.middlewares.use('/dev-runs', serve(RUNS));
  },
};
// The address the site is published at, for the link previews (they need absolute URLs).
// Vercel sets VERCEL_PROJECT_PRODUCTION_URL during a build; SITE_URL overrides it.
const SITE = (process.env.SITE_URL || (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : '')).replace(/\/$/, '');
// The public repository the making-of links to: REPO_URL at build time.
const REPO = process.env.REPO_URL || 'https://github.com/mats31/my-hero';
if (process.env.NODE_ENV === 'production' && (!SITE || !REPO)) console.warn(`\n  Link previews and the repository link need SITE_URL and REPO_URL (SITE_URL: "${SITE}", REPO_URL: "${REPO}").\n`);
const siteUrl = { name: 'site-url', transformIndexHtml: (html) => html.replaceAll('__SITE__', SITE).replaceAll('__REPO__', REPO || '#') };

// Two pages are built: the world (index.html) and the making-of. viewer.html is a dev tool
// for checking atlases (pnpm dev, then /viewer.html?hero=<slug>) and is not built.
export default defineConfig({
  plugins: [devHeroes, siteUrl],
  build: {
    rollupOptions: {
      input: { main: resolve(here, 'index.html'), makingOf: resolve(here, 'making-of.html') },
    },
  },
});
