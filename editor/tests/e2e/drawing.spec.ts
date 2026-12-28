import { expect, test, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { mockFontNetwork } from './helpers';

async function newEmptyDesign(page: Page) {
  await page.goto('/#/new');
  await page.getByRole('button', { name: 'Create design' }).click();
  await expect(page.getByText('Start with your artwork')).toBeVisible();
}

/** Canvas center in page coordinates (the hoop center). */
async function canvasCenter(page: Page) {
  const box = (await page.locator('.overlay-layer').boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

test.describe('drawing tools', () => {
  test('pen draws a closed fill', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('p');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x - 60, c.y - 40);
    await page.mouse.click(c.x + 60, c.y - 40);
    await page.mouse.click(c.x, c.y + 60);
    await page.mouse.click(c.x - 60, c.y - 40); // close on the first point
    await expect(page.locator('.row', { hasText: 'Fill 1' })).toBeVisible();
    await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  });

  test('run tool draws an open line finished with Enter', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('r');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x - 80, c.y);
    await page.mouse.click(c.x, c.y - 30);
    await page.mouse.click(c.x + 80, c.y);
    await page.keyboard.press('Enter');
    await expect(page.locator('.row', { hasText: 'Run' })).toBeVisible();
  });

  test('satin tool builds a column from rail clicks', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('s');
    const c = await canvasCenter(page);
    for (const [x, y] of [[-80, -10], [-80, 10], [0, -14], [0, 14], [80, -10], [80, 10]]) await page.mouse.click(c.x + x, c.y + y);
    await page.keyboard.press('Enter');
    await expect(page.locator('.row', { hasText: 'Satin 1' })).toBeVisible();
    await expect(page.getByLabel('Satin width in millimetres')).toBeVisible();
  });

  test('selections show their dimensions, live while scaling', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('u');
    const c = await canvasCenter(page);
    const zoom = Number((await page.locator('.zoom-val').innerText()).replace('%', '')) / 100; // px per mm
    await page.mouse.move(c.x, c.y);
    await page.mouse.down();
    await page.mouse.move(c.x + 40 * zoom, c.y + 20 * zoom, { steps: 4 });
    await page.mouse.up();
    const dims = page.locator('.sel-dims text');
    await expect(dims).toHaveText(/^40\.\d × 20\.\d mm$/);
    const handle = (await page.locator('[data-handle="corner:1,1"]').boundingBox())!;
    await page.mouse.move(handle.x + 4, handle.y + 4);
    await page.mouse.down();
    await page.mouse.move(handle.x + 4 + 40 * zoom, handle.y + 4 + 20 * zoom, { steps: 4 });
    // Roughly double (the drag starts at the handle, a few px off the corner).
    await expect
      .poll(async () => ((await dims.textContent()) ?? "").match(/[\d.]+/g)!.map(Number))
      .toEqual([expect.closeTo(80, -1), expect.closeTo(40, -1)]);
    await page.mouse.up();
  });

  test('specialty stitches: eyelet, buttonhole, satin styles, embossed fill and couching', async ({ page }) => {
    await newEmptyDesign(page);
    const c = await canvasCenter(page);
    const drag = async (x0: number, y0: number, x1: number, y1: number) => {
      await page.mouse.move(c.x + x0, c.y + y0);
      await page.mouse.down();
      await page.mouse.move(c.x + x1, c.y + y1, { steps: 5 });
      await page.mouse.up();
    };
    await page.keyboard.press('u');
    await page.getByRole('group', { name: 'Shape' }).getByRole('button', { name: 'Eyelet' }).click();
    await drag(-120, -40, -60, 20);
    await expect(page.locator('.row', { hasText: 'Eyelet' })).toBeVisible();
    // An eyelet is a satin ring: it gets the satin styles.
    await page.locator('#satinstyle').selectOption('s');
    await expect(page.locator('#satinstyle')).toHaveValue('s');
    await page.keyboard.press('u');
    await page.getByRole('group', { name: 'Shape' }).getByRole('button', { name: 'Buttonhole' }).click();
    await drag(0, -20, 140, 10);
    await expect(page.locator('.row', { hasText: 'Buttonhole' })).toBeVisible();
    // A plain rectangle with an embossed texture.
    await page.keyboard.press('u');
    await page.getByRole('group', { name: 'Shape' }).getByRole('button', { name: 'Rectangle' }).click();
    await drag(-120, 60, 120, 140);
    await page.locator('#texture').selectOption('diamond');
    await expect(page.locator('#texture')).toHaveValue('diamond');
    // Couching on a run line.
    await page.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Run' }).click();
    await page.locator('#runstyle').selectOption('couch');
    await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  });

  test('shapes tool drags a rectangle; select tool moves and nudges it', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('u');
    const c = await canvasCenter(page);
    await page.mouse.move(c.x - 50, c.y - 50);
    await page.mouse.down();
    await page.mouse.move(c.x + 50, c.y + 30, { steps: 5 });
    await page.mouse.up();
    await expect(page.locator('.row', { hasText: 'Rectangle 1' })).toBeVisible();
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('ControlOrMeta+d');
    await expect(page.locator('.row', { hasText: 'Rectangle 1 copy' })).toBeVisible();
    await page.keyboard.press('Delete');
    await expect(page.locator('.row', { hasText: 'copy' })).toHaveCount(0);
  });

  test('more lettering: slant, letters top to bottom and sewing order', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    const inline = page.getByLabel('Edit text');
    await expect(inline).toBeFocused();
    await page.keyboard.type('ABC');
    await page.keyboard.press('Enter');
    await expect(inline).toHaveCount(0);
    const w = page.getByLabel(/^Width in mm/);
    const num = async (l: typeof w) => parseFloat(await l.inputValue());
    const w0 = await num(w);
    await page.getByRole('button', { name: /^More lettering/ }).click();
    await page.getByLabel('Slant in degrees').fill('20');
    await page.getByLabel('Slant in degrees').press('Enter');
    await expect.poll(() => num(w)).toBeGreaterThan(w0 + 1);
    await page.getByRole('switch', { name: 'Letters top to bottom' }).click();
    await expect.poll(() => num(w)).toBeLessThan(w0 * 0.7);
    // Lettering is satin: its letters can be sewn from the middle out (caps).
    await page.locator('#partorder').selectOption('center');
    await expect(page.locator('#partorder')).toHaveValue('center');
  });

  test('team names: one file per name from a lettering object', async ({ page }) => {
    await page.route('**/studio-config', (r) => r.fulfill({ json: { apiUrl: '', everythingFree: true } }));
    let body = '';
    await page.route('**/api/studio/export', async (r) => {
      body = (r.request().postDataBuffer() ?? Buffer.alloc(0)).toString('latin1');
      await r.fulfill({ json: { job_id: 'job-t' } });
    });
    await page.route('**/preview/**', (r) => r.fulfill({ contentType: 'text/html', body: '<h1>Preview page</h1>' }));
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    const inline = page.getByLabel('Edit text');
    await expect(inline).toBeFocused();
    await page.keyboard.type('NAME');
    await page.keyboard.press('Enter');
    await expect(inline).toHaveCount(0);
    await page.getByRole('button', { name: 'Export' }).click();
    const dialog = page.getByRole('dialog', { name: 'Export design' });
    await dialog.getByRole('button', { name: /^Team names/ }).click();
    await dialog.getByLabel('Names, one per line').fill('Alex\nSam\nJordan\nSam');
    await expect(dialog.getByRole('status').last()).toContainText('3 names');
    await dialog.getByLabel('Also download a printable color sheet (PDF)').uncheck();
    await dialog.getByRole('button', { name: /Continue to download 3 \w+ names/ }).click();
    await page.waitForURL(/\/preview\/job-t$/);
    expect(body.match(/name="team"; filename/g)).toHaveLength(3);
    expect(body).toMatch(/name="team_name"\r\n\r\nJordan/);
  });

  test('lettering splits into letters that can each take a color', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    const inline = page.getByLabel('Edit text');
    await expect(inline).toBeFocused();
    await page.keyboard.type('HI');
    await page.keyboard.press('Enter');
    await expect(inline).toHaveCount(0);
    await page.getByRole('button', { name: /^More lettering/ }).click();
    await page.getByRole('button', { name: 'Split into letters (to color them separately)' }).click();
    await expect(page.locator('.toast').last()).toContainText(/Split into \d+ parts/);
    await expect(page.locator('.row', { hasText: '· part 2' })).toHaveCount(1);
  });

  test('lettering takes several lines with Shift+Enter, then aligns and spaces them', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    const inline = page.getByLabel('Edit text');
    await expect(inline).toBeFocused();
    await page.keyboard.type('Team');
    await page.keyboard.press('Shift+Enter');
    await page.keyboard.type('Captain');
    await expect(inline).toHaveValue('Team\nCaptain');
    await page.keyboard.press('Enter');
    await expect(inline).toHaveCount(0);
    await expect(page.locator('.row', { hasText: '“Team Captain”' })).toBeVisible();
    const height = page.getByLabel('Height in mm');
    const h1 = parseFloat(await height.inputValue());
    // Alignment and line spacing show only for text with several lines.
    const align = page.getByRole('group', { name: 'Line alignment' });
    await align.getByRole('button', { name: 'Left' }).click();
    await expect(align.getByRole('button', { name: 'Left' })).toHaveAttribute('aria-pressed', 'true');
    const spacing = page.getByLabel('Line spacing in millimetres');
    await spacing.fill('30');
    await spacing.press('Enter');
    await expect.poll(async () => parseFloat(await height.inputValue())).toBeGreaterThan(h1 + 10);
  });

  test('lettering tool types text in place on the canvas', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    const inline = page.getByLabel('Edit text');
    await expect(inline).toBeFocused();
    await page.keyboard.type('Hello');
    await page.keyboard.press('Enter');
    await expect(inline).toHaveCount(0);
    await expect(page.locator('.row', { hasText: '“Hello”' })).toBeVisible();
    // The right panel no longer holds a text field.
    await expect(page.getByRole('region', { name: 'Properties' }).getByRole('textbox', { name: 'Text', exact: true })).toHaveCount(0);
    // Double-click to edit again; Escape restores the text.
    const box = (await page.locator('.overlay-layer rect.selbox').boundingBox())!;
    await page.mouse.dblclick(box.x + box.width / 2, box.y + box.height / 2);
    await expect(page.getByLabel('Edit text')).toHaveValue('Hello');
    await page.keyboard.press('ControlOrMeta+a');
    await page.keyboard.type('Bye');
    await page.keyboard.press('Escape');
    await expect(page.locator('.row', { hasText: '“Hello”' })).toBeVisible();
    // Enter on a selected text starts editing too.
    await page.keyboard.press('Enter');
    await expect(page.getByLabel('Edit text')).toBeFocused();
    await page.keyboard.press('Escape');
  });

  test('lettering settings live in the Properties panel (nothing floats) and warn about tiny text', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    await page.keyboard.press('Enter');
    await expect(page.locator('.canvas-cell').getByRole('toolbar')).toHaveCount(0);
    const toolbar = page.getByRole('region', { name: 'Properties' }).getByRole('group', { name: 'Lettering' });
    await toolbar.getByLabel('Baseline').selectOption('up');
    await expect(toolbar.getByLabel('Arc radius in millimetres')).toBeVisible();
    const h = toolbar.getByLabel('Letter height in millimetres');
    await h.fill('4');
    await h.press('Enter');
    await page.getByRole('button', { name: /\d+ warnings?/ }).click();
    await expect(page.getByRole('dialog').getByText('Lettering too small')).toBeVisible();
  });

  test('lettering thickness makes the letters of any font thicker or thinner', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    // Type only once the text box has focus, or letters go to the tool shortcuts.
    await page.waitForFunction(() => ['TEXTAREA', 'INPUT'].includes(document.activeElement?.tagName ?? ''));
    await page.keyboard.type('BOLD');
    await page.keyboard.press('Enter');
    const lettering = page.getByRole('region', { name: 'Properties' }).getByRole('group', { name: 'Lettering' });
    const thickness = lettering.getByLabel('Letter thickness in millimetres');
    await expect(thickness).toHaveValue('0.0');
    const stitches = async () => parseInt(((await page.locator('.statusbar').textContent()) ?? '').match(/([\d,]+) stitches/)![1].replace(/,/g, ''), 10);
    await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
    // Wait for the count to settle (the letters' stitches can still be coming in under load).
    let before = await stitches();
    await expect
      .poll(async () => {
        await page.waitForTimeout(300);
        const now = await stitches();
        const same = now === before;
        before = now;
        return same;
      })
      .toBe(true);
    await thickness.fill('1');
    await thickness.press('Enter');
    await expect.poll(stitches).toBeGreaterThan(before);
    await thickness.fill('-0.4');
    await thickness.press('Enter');
    await expect.poll(stitches).toBeLessThan(before);
  });

  test('font picker lists every Google Font with previews and applies the choice', async ({ page }) => {
    await mockFontNetwork(page);
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: /^Font: Geist/ }).click();
    const picker = page.getByRole('dialog', { name: 'Choose a font' });
    await expect(picker.getByPlaceholder(/Search 1,\d{3} fonts/)).toBeVisible();
    // Rows are set in their own face.
    await expect(picker.getByRole('option', { name: 'Oswald' }).locator('.fp-name')).toHaveCSS('font-family', /Oswald|tn-oswald/);
    await picker.getByRole('button', { name: 'Script' }).click();
    await expect(picker.getByRole('option').first()).toContainText(/\w/);
    await picker.getByRole('button', { name: 'All' }).click();
    await picker.getByLabel('Search fonts').fill('lobster');
    await expect(picker.getByRole('option').first()).toHaveText(/Lobster/);
    await page.keyboard.press('Enter');
    await expect(page.getByRole('button', { name: /^Font: Lobster/ })).toBeVisible();
    await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
    // Keyboard navigation.
    await page.getByRole('button', { name: /^Font: Lobster/ }).click();
    await page.getByLabel('Search fonts').fill('open sans');
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog', { name: 'Choose a font' })).toHaveCount(0);
  });

  test('node tool moves a vertex', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('u');
    const c = await canvasCenter(page);
    await page.mouse.move(c.x - 50, c.y - 50);
    await page.mouse.down();
    await page.mouse.move(c.x + 50, c.y + 50, { steps: 4 });
    await page.mouse.up();
    await page.keyboard.press('a');
    const handles = page.locator('[data-handle^="node:"]');
    await expect(handles).toHaveCount(4);
    const box = (await handles.first().boundingBox())!;
    await page.mouse.move(box.x + 4, box.y + 4);
    await page.mouse.down();
    await page.mouse.move(box.x - 40, box.y - 40, { steps: 4 });
    await page.mouse.up();
    const after = (await handles.first().boundingBox())!;
    expect(after.x).toBeLessThan(box.x - 30);
  });

  test('measure tool shows a distance', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('m');
    const c = await canvasCenter(page);
    await page.mouse.move(c.x - 50, c.y);
    await page.mouse.down();
    await page.mouse.move(c.x + 50, c.y, { steps: 3 });
    await page.mouse.up();
    await expect(page.locator('.overlay-layer text', { hasText: / mm$/ })).toBeVisible();
  });
});

test.describe('transforming lettering', () => {
  async function addText(page: Page) {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    await expect(page.locator('.row', { hasText: '“Text”' })).toBeVisible();
    // The text opens for in-place editing; keep it as is.
    await page.keyboard.press('Enter');
    await expect(page.getByLabel('Edit text')).toHaveCount(0);
  }
  const height = (page: Page) => page.getByLabel('Letter height in millimetres');
  const selBox = async (page: Page) => (await page.locator('.overlay-layer rect.selbox').boundingBox())!;

  test('corner drag scales proportionally about the opposite corner', async ({ page }) => {
    await addText(page);
    const before = await selBox(page);
    const handle = (await page.locator('[data-handle="corner:1,1"]').boundingBox())!;
    await page.mouse.move(handle.x + 4, handle.y + 4);
    await page.mouse.down();
    // A fast drag with few events must not compound the scale.
    await page.mouse.move(handle.x + 4 + before.width / 2, handle.y + 4 + before.height / 2, { steps: 3 });
    await page.mouse.up();
    const after = await selBox(page);
    expect(Math.abs(after.x - before.x)).toBeLessThan(2);
    expect(Math.abs(after.y - before.y)).toBeLessThan(2);
    expect(after.width / before.width).toBeGreaterThan(1.3);
    expect(after.width / before.width).toBeLessThan(1.7);
    const h = Number(await height(page).inputValue());
    expect(h).toBeGreaterThan(13);
    expect(h).toBeLessThan(17);
    // Editing the text in place keeps the new size.
    await page.keyboard.press('Enter');
    await page.keyboard.press('End');
    await page.keyboard.type('s');
    await page.keyboard.press('Enter');
    await expect(page.locator('.row', { hasText: '“Texts”' })).toBeVisible();
    expect(Number(await height(page).inputValue())).toBeCloseTo(h, 1);
    // Undo restores the original size in one step.
    await page.keyboard.press('Escape');
    await page.locator('.overlay-layer').click({ position: { x: 5, y: 5 } });
    await page.keyboard.press('ControlOrMeta+z');
    await page.keyboard.press('ControlOrMeta+z');
    await page.locator('.row', { hasText: '“Text”' }).click();
    await expect(height(page)).toHaveValue('10.0');
  });

  test('text can be dragged by grabbing between its letters', async ({ page }) => {
    await addText(page);
    const box = await selBox(page);
    // Release the selection first, then grab the middle of the text box.
    await page.keyboard.press('Escape');
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 80, box.y + box.height / 2 + 40, { steps: 2 });
    await page.mouse.up();
    const after = await selBox(page);
    expect(after.x - box.x).toBeGreaterThan(75);
    expect(after.x - box.x).toBeLessThan(85);
    expect(after.y - box.y).toBeGreaterThan(35);
    expect(after.y - box.y).toBeLessThan(45);
  });
});

test.describe('lettering shapes and monograms', () => {
  test('text can run around a circle or a spiral and be warped', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const c = await canvasCenter(page);
    await page.mouse.click(c.x, c.y);
    await page.keyboard.type('ROUND AND ROUND WE GO');
    await page.keyboard.press('Enter');
    const lettering = page.getByRole('region', { name: 'Properties' }).getByRole('group', { name: 'Lettering' });
    const status = page.locator('.statusbar');
    await lettering.getByLabel('Baseline').selectOption('circle');
    await expect(lettering.getByLabel(/Arc radius/)).toHaveCount(0);
    await lettering.getByLabel('Baseline').selectOption('spiral');
    await expect(lettering.getByLabel('Spiral radius in millimetres')).toBeVisible();
    await lettering.getByLabel('Warp').selectOption('arch');
    await expect(lettering.getByLabel('Warp amount in percent')).toHaveValue('50');
    await expect(status).toContainText(/[1-9][\d,]* stitches/);
  });

  test('the lettering tool builds a grouped three-letter monogram', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const opts = page.getByRole('region', { name: 'Monogram' }).or(page.locator('section').filter({ has: page.getByRole('heading', { name: 'Monogram' }) }));
    await opts.getByLabel('Initials').fill('jdk');
    await expect(opts.getByLabel('Initials')).toHaveValue('JDK');
    await opts.getByRole('button', { name: 'Add monogram' }).click();
    await expect(page.locator('.seq-list .row')).toHaveCount(3);
    await expect(page.getByRole('button', { name: 'Ungroup (⇧⌘G)' })).toBeVisible();
  });

  test('a monogram can have a laurel wreath and a circle border', async ({ page }) => {
    await newEmptyDesign(page);
    await page.keyboard.press('t');
    const opts = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Monogram' }) });
    await opts.getByLabel('Initials').fill('AB');
    await opts.getByLabel('Ornament').selectOption('laurel');
    await opts.getByLabel('Border').selectOption('circle');
    await opts.getByRole('button', { name: 'Add monogram' }).click();
    // Stem and leaves, two letters, then the border sewn last.
    await expect(page.locator('.seq-list .row')).toHaveCount(5);
    await expect(page.locator('.seq-list .row').last()).toContainText('Circle border');
    await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  });
});

test('lettering can use a font file you add', async ({ page }) => {
  await mockFontNetwork(page);
  await newEmptyDesign(page);
  await page.keyboard.press('t');
  const c = await canvasCenter(page);
  await page.mouse.click(c.x, c.y);
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: /^Font: Geist/ }).click();
  const picker = page.getByRole('dialog', { name: 'Choose a font' });
  const ttf = readFileSync(new URL('../../public/lettering/pacifico.ttf', import.meta.url));
  const chooser = page.waitForEvent('filechooser');
  await picker.getByRole('button', { name: 'Add font file…' }).click();
  await (await chooser).setFiles({ name: 'MyScript.ttf', mimeType: 'font/ttf', buffer: ttf });
  await expect(page.getByRole('button', { name: /^Font: Pacifico/ })).toBeVisible();
  await page.getByRole('button', { name: /^Font: Pacifico/ }).click();
  await picker.getByRole('button', { name: 'Yours' }).click();
  await expect(picker.getByRole('option', { name: /Pacifico/ })).toHaveCount(1);
});

test('small lettering can follow its strokes', async ({ page }) => {
  await newEmptyDesign(page);
  await page.keyboard.press('t');
  const c = await canvasCenter(page);
  await page.mouse.click(c.x, c.y);
  await page.keyboard.type('Hello');
  await page.keyboard.press('Enter');
  const status = page.locator('.statusbar .chip').first();
  await expect(status).toContainText(/[1-9][\d,]* stitches/);
  const before = await status.innerText();
  await page.getByRole('switch', { name: 'Follow strokes' }).click();
  await expect(page.getByRole('switch', { name: 'Follow strokes' })).toHaveAttribute('aria-checked', 'true');
  await expect(status).not.toHaveText(before);
});

test('drawing freehand, closing a line, mirrored copies and a basting box', async ({ page }) => {
  await newEmptyDesign(page);
  // Pen: press and drag draws freehand; ending near the start makes a fill.
  await page.keyboard.press('p');
  const c = await canvasCenter(page);
  await page.mouse.move(c.x - 80, c.y - 60);
  await page.mouse.down();
  for (let a = 0; a <= 340; a += 20) {
    const t = (a * Math.PI) / 180;
    await page.mouse.move(c.x - 80 + 40 * Math.sin(t), c.y - 20 - 40 * Math.cos(t), { steps: 2 });
  }
  await page.mouse.up();
  await expect(page.locator('.row', { hasText: 'Fill 1' })).toBeVisible();

  // Run: an open freehand line, then Close shape lets it become a fill.
  await page.keyboard.press('r');
  await page.mouse.move(c.x + 20, c.y + 20);
  await page.mouse.down();
  await page.mouse.move(c.x + 80, c.y + 20, { steps: 6 });
  await page.mouse.move(c.x + 80, c.y + 80, { steps: 6 });
  await page.mouse.up();
  await page.locator('.row', { hasText: 'Run' }).click();
  const props = page.getByRole('region', { name: 'Properties' });
  await props.getByRole('button', { name: 'Close shape' }).click();
  await props.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Tatami' }).click();
  await expect(props.getByRole('button', { name: 'Close shape' })).toHaveCount(0);

  // Mirror the fill to the right.
  await page.locator('.row', { hasText: 'Fill 1' }).click();
  await page.getByRole('button', { name: /Copies and backgrounds/ }).click();
  await page.getByRole('button', { name: 'Add mirrored copies' }).click();
  await expect(page.locator('.row')).toHaveCount(3);

  // Basting box adds stitches.
  await page.keyboard.press('Escape');
  const total = async () => Number((await page.locator('.statusbar .chip').first().innerText()).replace(/[^\d]/g, ''));
  await expect.poll(total).toBeGreaterThan(0);
  const before = await total();
  await page.getByRole('switch', { name: 'Sew a basting box around the design first' }).click();
  await expect.poll(total).toBeGreaterThan(before);
});

test('a line curves a fill, and a fill blends into a second color', async ({ page }) => {
  await newEmptyDesign(page);
  const c = await canvasCenter(page);
  // A rectangle fill.
  await page.keyboard.press('u');
  await page.mouse.move(c.x - 100, c.y - 60);
  await page.mouse.down();
  await page.mouse.move(c.x + 100, c.y + 60, { steps: 4 });
  await page.mouse.up();
  await page.locator('.row').first().click();
  await page.getByRole('region', { name: 'Properties' }).getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Tatami' }).click();
  // A curved line across it.
  await page.keyboard.press('r');
  await page.mouse.move(c.x - 110, c.y + 20);
  await page.mouse.down();
  await page.mouse.move(c.x, c.y - 40, { steps: 6 });
  await page.mouse.move(c.x + 110, c.y + 20, { steps: 6 });
  await page.mouse.up();
  await page.locator('.row').nth(0).click();
  await page.locator('.row').nth(1).click({ modifiers: ['Shift'] });
  await page.getByRole('button', { name: 'Curve the fill along the line' }).click();
  await expect(page.locator('.row')).toHaveCount(1);
  const props = page.getByRole('region', { name: 'Properties' });
  await expect(props.getByText('Rows follow a line')).toBeVisible();
  await props.getByRole('button', { name: 'Blend into another color' }).click();
  await expect(page.locator('.row')).toHaveCount(2);
  await expect(page.locator('.row', { hasText: 'blend' })).toBeVisible();
  await expect(page.locator('.statusbar')).toContainText('2 colors');
});

test('lettering runs along a line you draw', async ({ page }) => {
  await newEmptyDesign(page);
  const c = await canvasCenter(page);
  await page.keyboard.press('t');
  await page.mouse.click(c.x, c.y - 120);
  await page.waitForFunction(() => ['TEXTAREA', 'INPUT'].includes(document.activeElement?.tagName ?? ''));
  await page.keyboard.type('ON A LINE');
  await page.keyboard.press('Enter');
  // A wavy line drawn freehand with Run.
  await page.keyboard.press('r');
  await page.mouse.move(c.x - 150, c.y);
  await page.mouse.down();
  for (let i = 0; i <= 30; i++) await page.mouse.move(c.x - 150 + i * 10, c.y - 40 * Math.sin((i / 30) * Math.PI * 2), { steps: 2 });
  await page.mouse.up();
  await page.locator('.row').nth(0).click();
  await page.locator('.row').nth(1).click({ modifiers: ['Shift'] });
  await page.getByRole('button', { name: 'Put the text on the line' }).click();
  await expect(page.locator('.row')).toHaveCount(1);
  await expect(page.locator('.row')).toContainText('ON A LINE');
  const lettering = page.getByRole('region', { name: 'Properties' }).getByRole('group', { name: 'Lettering' });
  await expect(lettering.getByLabel('Baseline')).toHaveValue('line');
  await lettering.getByRole('button', { name: 'Below' }).click();
  await expect(lettering.getByRole('button', { name: 'Below' })).toHaveAttribute('aria-pressed', 'true');
  // Back to straight text.
  await lettering.getByLabel('Baseline').selectOption('straight');
  await expect(lettering.getByRole('group', { name: 'Side of the line' })).toHaveCount(0);
});

test('click-to-fill fills the space that lines close in, and redwork sews the lines in one pass', async ({ page }) => {
  await newEmptyDesign(page);
  const c = await canvasCenter(page);
  // A triangle drawn as three separate run lines; ends snap onto each other's points.
  const pts = [
    [c.x - 100, c.y + 60],
    [c.x + 100, c.y + 60],
    [c.x, c.y - 100],
  ];
  for (let i = 0; i < 3; i++) {
    const a = pts[i];
    const b = pts[(i + 1) % 3];
    await page.keyboard.press('r');
    await page.mouse.click(a[0] + 2, a[1] + 2);
    await page.mouse.click(b[0], b[1]);
    await page.keyboard.press('Enter');
  }
  await expect(page.locator('.row')).toHaveCount(3);
  await page.keyboard.press('f');
  const opts = page.getByRole('region', { name: 'Fill' }).or(page.locator('section').filter({ has: page.getByRole('heading', { name: 'Fill' }) }));
  await opts.getByRole('button', { name: 'Click an area' }).click();
  await page.mouse.click(c.x, c.y);
  await expect(page.locator('.row')).toHaveCount(4);
  await expect(page.locator('.row', { hasText: 'Fill 4' })).toBeVisible();
  // Outside the triangle there is nothing to fill.
  await page.mouse.click(c.x + 200, c.y - 150);
  await expect(page.getByText(/isn’t closed in/)).toBeVisible();
  await expect(page.locator('.row')).toHaveCount(4);
  // Redwork: the three lines become one run.
  await page.keyboard.press('v');
  await page.locator('.row', { hasText: 'Run 1' }).click();
  await page.locator('.row', { hasText: 'Run 2' }).click({ modifiers: ['Shift'] });
  await page.locator('.row', { hasText: 'Run 3' }).click({ modifiers: ['Shift'] });
  await page.getByRole('button', { name: 'Sew the lines in one pass (redwork)' }).click();
  await expect(page.locator('.row')).toHaveCount(2);
  await expect(page.locator('.row', { hasText: 'Redwork' })).toBeVisible();
});

test('one letter of lettering can be raised, sized and turned', async ({ page }) => {
  await newEmptyDesign(page);
  await page.keyboard.press('t');
  const c = await canvasCenter(page);
  await page.mouse.click(c.x, c.y);
  await page.waitForFunction(() => ['TEXTAREA', 'INPUT'].includes(document.activeElement?.tagName ?? ''));
  await page.keyboard.type('ABC');
  await page.keyboard.press('Enter');
  const lettering = page.getByRole('region', { name: 'Properties' }).getByRole('group', { name: 'Lettering' });
  await lettering.getByRole('button', { name: /One letter/ }).click();
  await lettering.getByRole('button', { name: 'Letter 2: B' }).click();
  const size = () => page.locator('.statusbar').textContent();
  const before = await size();
  const raise = lettering.getByLabel('Raise the letter in millimetres');
  await raise.fill('5');
  await raise.press('Enter');
  await expect.poll(size).not.toBe(before);
  await expect(lettering.getByRole('button', { name: 'Letter 2: B' })).toHaveClass(/changed/);
  await lettering.getByRole('button', { name: 'Reset this letter' }).click();
  await expect(lettering.getByRole('button', { name: 'Letter 2: B' })).not.toHaveClass(/changed/);
});

test('hand stitch and backstitch runs, 3D puff satin, and fabric advice', async ({ page }) => {
  await newEmptyDesign(page);
  const c = await canvasCenter(page);
  await page.keyboard.press('r');
  await page.mouse.click(c.x - 100, c.y);
  await page.mouse.click(c.x + 100, c.y);
  await page.keyboard.press('Enter');
  await page.locator('.row').first().click();
  const props = page.getByRole('region', { name: 'Properties' });
  const stitches = async () => parseInt(((await page.locator('.statusbar').textContent()) ?? '').match(/([\d,]+) stitches/)![1].replace(/,/g, ''), 10);
  await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  const single = await stitches();
  await props.getByLabel('Style').selectOption('hand');
  await expect.poll(stitches).toBeGreaterThan(single);
  await props.getByLabel('Style').selectOption('back');
  await expect(props.getByLabel('Style')).toHaveValue('back');
  // A satin line made puffy.
  await props.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Satin' }).click();
  const flat = await stitches();
  await props.getByRole('switch', { name: '3D puff (foam)' }).click();
  await expect(props.getByText(/closed ends that cut the foam/)).toBeVisible();
  await expect.poll(stitches).toBeGreaterThan(flat);
  // Fabric advice in the Design panel.
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'What to use with this fabric' }).click();
  await expect(page.locator('.advice-list')).toContainText('Stabilizer');
  await page.getByLabel('Fabric', { exact: true }).selectOption('towel');
  await expect(page.locator('.advice-list')).toContainText('Water-soluble film, always');
});

test('advanced part 4: carve, own motif, tartan, round corners, branch, continue a line', async ({ page }) => {
  await newEmptyDesign(page);
  const c = await canvasCenter(page);
  const props = page.getByRole('region', { name: 'Properties' });
  const rect = async (x0: number, y0: number, x1: number, y1: number) => {
    await page.keyboard.press('u');
    await page.mouse.move(c.x + x0, c.y + y0);
    await page.mouse.down();
    await page.mouse.move(c.x + x1, c.y + y1, { steps: 4 });
    await page.mouse.up();
  };
  const line = async (pts: [number, number][]) => {
    await page.keyboard.press('r');
    for (const [x, y] of pts) await page.mouse.click(c.x + x, c.y + y);
    await page.keyboard.press('Enter');
  };
  // A fill with a carved line.
  await rect(-150, -80, 0, 40);
  await page.locator('.row').first().click();
  await props.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Tatami' }).click();
  await line([[-140, -70], [-10, 30]]);
  await page.locator('.row').nth(0).click();
  await page.locator('.row').nth(1).click({ modifiers: ['Shift'] });
  await page.getByRole('button', { name: 'Carve the line into the fill' }).click();
  await expect(page.locator('.row')).toHaveCount(1);
  await expect(props.getByText('1 carved line')).toBeVisible();

  // A line becomes the fill's own motif.
  await line([[-140, 60], [-100, 40], [-60, 60]]);
  await page.locator('.row').nth(0).click();
  await page.locator('.row').nth(1).click({ modifiers: ['Shift'] });
  await page.getByRole('button', { name: 'Use the line as the motif' }).click();
  await expect(page.locator('.row')).toHaveCount(1);
  await expect(props.getByRole('radio', { name: 'Your motif' })).toHaveAttribute('aria-checked', 'true');

  // Tartan pattern.
  await page.locator('#pattern').selectOption('tartan');
  await expect(page.locator('#pattern')).toHaveValue('tartan');

  // A second fill, rounded and branched with the first.
  await rect(20, -80, 150, 40);
  await page.locator('.row').first().click();
  await props.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Tatami' }).click();
  await page.getByRole('button', { name: /^Advanced/ }).click();
  await props.getByRole('button', { name: 'Round', exact: true }).click();
  await page.locator('.row').nth(0).click();
  await page.locator('.row').nth(1).click({ modifiers: ['Shift'] });
  await page.getByRole('button', { name: 'Branch them (fewer trims)' }).click();
  await expect(page.getByRole('button', { name: 'Unbranch' })).toBeVisible();

  // Continue a line: it keeps its name and grows by the new points.
  await line([[-100, 120], [-50, 120]]);
  const rows = await page.locator('.row').count();
  await page.locator('.row').last().click();
  await props.getByRole('button', { name: 'Continue the line' }).click();
  await page.mouse.click(c.x, c.y + 150);
  await page.keyboard.press('Enter');
  await expect(page.locator('.row')).toHaveCount(rows);
});
