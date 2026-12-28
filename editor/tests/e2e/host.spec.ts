import { expect, test, type Page } from '@playwright/test';
import { LOGO_SVG } from './helpers';

/** The editor inside a page of its own site, which offers places on a cap. */
async function inHostPage(page: Page) {
  await page.route('**/site.js', (r) =>
    r.fulfill({ contentType: 'text/javascript', body: `EDITOR_SITE = ${JSON.stringify({ upload: false, place: { label: 'Put on cap', spots: [{ id: 'front', label: 'Front' }, { id: 'side', label: 'Side' }] } })};` }),
  );
  await page.route('**/host.html', (r) =>
    r.fulfill({
      contentType: 'text/html',
      body: `<body style="margin:0"><iframe id="f" src="/" style="width:1400px;height:860px;border:0"></iframe>
        <script>window.got=[];addEventListener('message',(e)=>window.got.push(e.data));</script></body>`,
    }),
  );
  await page.goto('/host.html');
  await expect.poll(() => page.evaluate(() => (window as never as { got: { editor: string }[] }).got.map((m) => m.editor))).toContain('ready');
  const editor = page.frameLocator('#f');
  const open = (req: object) => page.evaluate((r) => (document.getElementById('f') as HTMLIFrameElement).contentWindow!.postMessage({ editor: 'open', ...r }, location.origin), req);
  const last = () => page.evaluate(() => (window as never as { got: Record<string, unknown>[] }).got.at(-1)!);
  return { editor, open, last };
}

test('a page opens its artwork here and gets the sewn design back for the place picked', async ({ page }) => {
  const { editor, open, last } = await inHostPage(page);
  await open({ ref: 'a', name: 'Crest', svg: LOGO_SVG, widthMm: 50, place: 'side', look: 'puff' });
  await expect(editor.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  await editor.getByRole('button', { name: 'Put on cap' }).click();
  const pop = editor.getByRole('dialog', { name: 'Put on cap' });
  await expect(pop.getByRole('button', { name: 'Side', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await pop.getByRole('button', { name: 'Put on cap' }).click();
  await expect.poll(async () => (await last()).editor).toBe('place');
  const placed = (await last()) as { place: string; look: string; name: string; picture: string; widthMm: number; stitches: { runs: unknown[] }[]; project: { objects: unknown[]; id: string } };
  expect(placed).toMatchObject({ place: 'side', look: 'puff', name: 'Crest' });
  expect(placed.picture).toMatch(/^data:image\/png;base64,.{1000}/);
  expect(placed.widthMm).toBeGreaterThan(48);
  expect(placed.widthMm).toBeLessThan(56);
  expect(placed.stitches.length).toBeGreaterThan(0);
  expect(placed.project.objects.length).toBeGreaterThan(0);
  // Opening it again opens the same design, not a copy.
  await open({ ref: 'b', project: placed.project });
  await expect.poll(last).toMatchObject({ editor: 'opened', ref: 'b', id: placed.project.id });
});

test('a picture opens in the tracer as wide as the page asks, and again if it was not traced', async ({ page }) => {
  const { editor, open, last } = await inHostPage(page);
  const picture = await page.evaluate(() => {
    const c = Object.assign(document.createElement('canvas'), { width: 400, height: 200 });
    const g = c.getContext('2d')!;
    g.fillStyle = '#c8282e';
    g.fillRect(20, 20, 360, 160);
    return c.toDataURL();
  });
  const dialog = editor.getByRole('dialog', { name: 'Trace image' });
  for (const ref of ['a', 'b']) {
    await open({ ref, id: 'cap-pic', name: 'Logo', picture, widthMm: 70 });
    await expect.poll(last).toMatchObject({ editor: 'opened', ref, id: 'cap-pic' });
    await expect(dialog.getByLabel('Longest side in millimetres')).toHaveValue('70');
    await dialog.getByRole('button', { name: 'Cancel' }).click();
    await open({ ref: 'x', name: 'Other', svg: LOGO_SVG });
    await expect.poll(last).toMatchObject({ editor: 'opened', ref: 'x' });
  }
});

test('a page can start the editor with lettering', async ({ page }) => {
  const { editor, open, last } = await inHostPage(page);
  await open({ ref: 't', name: 'Name', text: { content: 'DALLAS', color: '#ff5500' }, widthMm: 90 });
  await expect.poll(last).toMatchObject({ editor: 'opened', ref: 't' });
  await expect(editor.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  await expect(editor.locator('.panel')).toContainText('DALLAS');
});

test('on its own the editor offers no place button', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Open the sample design' }).click();
  await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  await expect(page.getByRole('button', { name: 'Put on cap' })).toHaveCount(0);
});
