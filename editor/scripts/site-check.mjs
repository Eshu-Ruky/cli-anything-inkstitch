/**
 * Does an installed editor work on a site? Opens the folder `editor install` wrote in a real
 * browser, draws a shape, saves it, and checks what the site would receive. The sites' updaters
 * run this on a new version before it goes live.
 *
 *   node scripts/site-check.mjs <folder> <base address> [folder for the saved design]
 *
 * Needs Playwright with Chromium. With the last argument it writes design.vp3 (the editor's own
 * stitches) and design.tatami.json (for `document import-design`) there.
 */
import { createServer } from 'node:http';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { extname, join, normalize, resolve } from 'node:path';
import { chromium } from 'playwright';

/** What a site that saves in the editor answers. */
const FILE = { 'content-disposition': 'attachment; filename="design.zip"', 'content-type': 'application/zip' };

const [folder, base = '/studio/', out] = process.argv.slice(2);
if (!folder || !base.startsWith('/') || !base.endsWith('/')) {
  console.error('usage: node site-check.mjs <folder> </base/> [out folder]');
  process.exit(2);
}
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' };

/** What the editor posted: file or field name to its bytes. */
async function readForm(body, type) {
  const form = await new Response(body, { headers: { 'Content-Type': type } }).formData();
  const got = {};
  for (const [k, v] of form) got[k] = typeof v === 'string' ? v : Buffer.from(await v.arrayBuffer());
  return got;
}

const here = /"download": "here"/.test(await readFile(join(folder, 'site.js'), 'utf8'));
let saved = null;
const server = createServer(async (req, res) => {
  const path = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  try {
    if (path === '/studio-config') return res.setHeader('Content-Type', 'application/json').end('{"apiUrl":"","everythingFree":true}');
    if (path === '/api/studio/export') {
      const chunks = [];
      for await (const c of req) chunks.push(c);
      saved = await readForm(Buffer.concat(chunks), req.headers['content-type']);
      return res.setHeader('Content-Type', 'application/json').end('{"job_id":"check"}');
    }
    if (path.startsWith('/preview/')) return res.setHeader('Content-Type', 'text/html').end('<h1>Preview</h1>');
    if (!path.startsWith(base)) return res.writeHead(404).end();
    const file = normalize(join(resolve(folder), path === base ? 'index.html' : path.slice(base.length)));
    if (!file.startsWith(resolve(folder))) return res.writeHead(403).end();
    const data = await readFile(file);
    res.setHeader('Content-Type', TYPES[extname(file)] ?? 'application/octet-stream').end(data);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const origin = `http://127.0.0.1:${server.address().port}`;

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const errors = [];
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(20_000);
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('response', (r) => r.url().startsWith(origin) && r.status() >= 400 && errors.push(`${r.status()} ${r.url()}`));
  // Nothing outside the site is needed to draw and save.
  await page.route((u) => u.origin !== origin && u.protocol.startsWith('http'), async (r) => {
    if (new URL(r.request().url()).pathname !== '/api/studio/export') return r.abort();
    saved = await readForm(r.request().postDataBuffer(), r.request().headers()['content-type']);
    const cors = { 'access-control-allow-origin': '*', 'access-control-expose-headers': 'content-disposition' };
    return r.fulfill(here ? { headers: { ...cors, ...FILE }, body: 'PK' } : { headers: cors, json: { job_id: 'check' } });
  });

  await page.goto(`${origin}${base}#/new`);
  await page.getByRole('button', { name: /^Skip/ }).click(); // the first visit's tour
  await page.getByRole('button', { name: 'Create design' }).click();
  await page.getByRole('button', { name: 'Start with a blank canvas' }).click();
  await page.keyboard.press('u');
  const box = await page.locator('.overlay-layer').boundingBox();
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  await page.mouse.move(x - 60, y - 50);
  await page.mouse.down();
  await page.mouse.move(x + 60, y + 40, { steps: 4 });
  await page.mouse.up();
  await page.locator('.statusbar', { hasText: /[1-9][\d,]* stitches/ }).waitFor();
  await page.getByRole('button', { name: 'Export' }).click();
  await page.getByRole('dialog', { name: 'Export design' }).getByRole('button', { name: /^(Continue to d|D)ownload/ }).click();
  if (here) await page.getByText('Downloaded design.zip').waitFor();
  else await page.waitForURL(/\/preview\/check$/);
} catch (e) {
  errors.push(e.message.split('\n').slice(0, 3).join(' '));
} finally {
  await browser.close();
  server.close();
}

let design = {};
if (!saved) errors.push('nothing was saved');
else {
  if (!saved.design?.subarray(0, 4).equals(Buffer.from('%vsm'))) errors.push('the saved stitches are not a VP3 file');
  design = JSON.parse(saved.project?.toString() || '{}');
  if (design.format !== 'tatami-project' || design.objects?.length !== 1) errors.push('the design itself was not sent with it');
}
if (errors.length) {
  console.error(`The editor does not work:\n- ${errors.join('\n- ')}`);
  process.exit(1);
}
if (out) {
  await mkdir(out, { recursive: true });
  await writeFile(join(out, 'design.vp3'), saved.design);
  await writeFile(join(out, 'design.tatami.json'), saved.project);
}
console.log(`The editor works: drew "${design.objects[0].name}" and saved it (${saved.design.length} bytes of stitches).`);
