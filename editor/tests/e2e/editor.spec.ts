import { expect, test, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { chooseFile, LOGO_SVG, makePng, openSample, withoutFilePickers } from './helpers';

const stitchTotal = async (page: Page) => Number((await page.locator('.statusbar .chip').first().innerText()).replace(/[^\d]/g, ''));

test.describe('editor', () => {
  test('switches views and edits object properties with undo/redo', async ({ page }) => {
    await openSample(page);
    for (const v of ['Artwork', 'Objects', 'Stitches', 'Realistic']) {
      await page.getByRole('group', { name: 'View' }).getByRole('button', { name: v }).click();
      await expect(page.getByRole('group', { name: 'View' }).getByRole('button', { name: v })).toHaveAttribute('aria-pressed', 'true');
    }
    await page.locator('.row', { hasText: 'Badge fill' }).click();
    await expect(page.getByRole('region', { name: 'Properties' })).toContainText('Badge fill');
    // Global settings are not repeated per object; they stay in the Design section.
    await expect(page.getByRole('region', { name: 'Properties' }).getByText('Fabric', { exact: true })).toHaveCount(0);
    await expect(page.getByRole('region', { name: 'Design' }).getByLabel('Fabric', { exact: true })).toBeVisible();
    const angle = page.getByLabel('Angle in degrees');
    await expect(angle).toHaveValue('45');
    await angle.fill('90');
    await angle.press('Enter');
    await expect(page.locator('.topbar[data-save-state="saved"]')).toHaveCount(1);
    await page.keyboard.press('ControlOrMeta+z');
    await expect(angle).toHaveValue('45');
    await page.keyboard.press('ControlOrMeta+Shift+z');
    await expect(angle).toHaveValue('90');
    await page.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Contour' }).click();
    await expect(page.getByLabel('Contour spacing in millimetres')).toBeVisible();
  });

  test('hides, locks and reorders objects', async ({ page }) => {
    await openSample(page);
    const before = await stitchTotal(page);
    await page.getByRole('button', { name: 'Hide Inner ring' }).click();
    await expect.poll(() => stitchTotal(page)).toBeLessThan(before);
    await page.getByRole('button', { name: 'Show Inner ring' }).click();
    await page.getByRole('button', { name: 'Lock Star' }).click();
    await expect(page.getByRole('button', { name: 'Unlock Star' })).toBeVisible();
    await page.locator('.row', { hasText: 'Star' }).click();
    await expect(page.getByRole('region', { name: 'Properties' }).getByText('Locked', { exact: true })).toBeVisible();
    // Move Border up with Alt+ArrowUp.
    await page.locator('.row', { hasText: 'Border' }).click();
    await page.keyboard.press('Alt+ArrowUp');
    const names = await page.locator('.row .row-name').allInnerTexts();
    expect(names.indexOf('Border')).toBeLessThan(names.indexOf('Star'));
    await page.getByRole('button', { name: 'Auto-order by color' }).click();
  });

  test('renames objects and the design, and autosaves across reloads', async ({ page }) => {
    await openSample(page);
    await page.locator('.row-name', { hasText: 'Star' }).dblclick();
    await page.getByLabel('Object name').fill('Gold star');
    await page.getByLabel('Object name').press('Enter');
    // The design's name in the top bar (its tab has a close button with the name in it too).
    await page.getByRole('button', { name: 'Harbor Club Badge', exact: true }).click();
    await page.getByLabel('Design name').fill('Harbor Badge v2');
    await page.getByLabel('Design name').press('Enter');
    await expect(page.locator('.topbar[data-save-state="saved"]')).toHaveCount(1);
    await page.reload();
    await expect(page.getByText('Gold star')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Harbor Badge v2', exact: true })).toBeVisible();
  });

  test('recolors threads and assigns threads to the selection', async ({ page }) => {
    await openSample(page);
    await page.locator('.thread-chip', { hasText: 'Gold' }).dblclick();
    await page.getByRole('dialog', { name: /Edit thread Gold/ }).getByLabel('Name').fill('Sun');
    await page.getByRole('dialog', { name: /Edit thread/ }).getByLabel(/Madeira Rayon #/).fill('1024');
    await page.getByRole('button', { name: 'Done' }).click();
    await expect(page.locator('.thread-chip', { hasText: 'Sun' })).toBeVisible();
    await page.locator('.row', { hasText: 'Star' }).click();
    await page.locator('.thread-chip', { hasText: 'Navy' }).click();
    // Navy, Gold, Navy (star), Gold: four color blocks now.
    await expect(page.locator('.block-head')).toHaveCount(4);
  });

  test('the thread picker in Properties shows thread colors and works with the keyboard', async ({ page }) => {
    await openSample(page);
    await page.locator('.row', { hasText: 'Star' }).click();
    const picker = page.getByRole('region', { name: 'Properties' }).getByRole('button', { name: 'Thread: Gold' });
    await expect(picker.locator('.swatch-dot')).toHaveCSS('background-color', 'rgb(212, 164, 58)');
    await picker.click();
    const list = page.getByRole('listbox', { name: 'Thread' });
    await expect(list.getByRole('option')).toHaveCount(2);
    await expect(list.getByRole('option', { name: /Navy/ }).locator('.swatch-dot')).toHaveCSS('background-color', 'rgb(36, 53, 122)');
    await page.keyboard.press('ArrowUp');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('region', { name: 'Properties' }).getByRole('button', { name: 'Thread: Navy' })).toBeVisible();
    // Multi-selection with different threads shows "Mixed".
    await page.locator('.row', { hasText: 'Border' }).click({ modifiers: ['Shift'] });
    await expect(page.getByRole('button', { name: 'Thread: mixed' })).toBeVisible();
  });

  test('threads can be edited and removed from the strip', async ({ page }) => {
    await openSample(page);
    // Edit via the pencil button.
    await page.getByRole('button', { name: 'Edit Navy' }).click();
    await page.getByRole('dialog', { name: /Edit thread Navy/ }).getByLabel('Name').fill('Midnight');
    await page.getByRole('button', { name: 'Done' }).click();
    await expect(page.locator('.thread-chip', { hasText: 'Midnight' })).toBeVisible();
    // An unused thread is removed straight away.
    await page.getByRole('button', { name: 'Add thread color' }).click();
    await page.getByRole('button', { name: 'Done' }).click();
    await expect(page.locator('.thread-chip')).toHaveCount(3);
    const added = (await page.locator('.thread-chip').nth(2).innerText()).replace(/^\d+ · /, '');
    await page.getByRole('button', { name: `Remove ${added}` }).click();
    await expect(page.locator('.thread-chip')).toHaveCount(2);
    // A used thread asks for a replacement.
    await page.getByRole('button', { name: 'Remove Gold' }).click();
    const dlg = page.getByRole('dialog', { name: /Edit thread Gold/ });
    await expect(dlg.getByText('3 objects use Gold')).toBeVisible();
    await dlg.getByRole('button', { name: 'Remove thread' }).click();
    await expect(page.locator('.thread-chip')).toHaveCount(1);
    await expect(page.locator('.block-head')).toHaveCount(1);
    await page.keyboard.press('ControlOrMeta+z');
    await expect(page.locator('.thread-chip')).toHaveCount(2);
  });

  test('export sends the design to the site to pay or claim it free, with a color sheet', async ({ page }) => {
    // Machine files are paid, the first one free: the studio hands the design (as VP3, which keeps
    // the real thread colors) to the site's API, then goes to the site's preview page.
    await page.route('**/studio-config', (r) => r.fulfill({ json: { apiUrl: '', everythingFree: false } }));
    let sent: { format?: string; name?: string; magic?: string; parts?: number; sewn?: boolean } = {};
    await page.route('**/api/studio/export', async (r) => {
      const body = r.request().postDataBuffer() ?? Buffer.alloc(0);
      const text = body.toString('latin1');
      // The design for the site's stitch engine, with the editor's own stitches beside each part.
      const design = JSON.parse(text.match(/filename="design\.tatami\.json"[^{]*?\r\n\r\n(.*?)\r\n--/s)![1]);
      sent = {
        format: text.match(/name="output_format"\r\n\r\n(\w+)/)?.[1],
        name: text.match(/name="name"\r\n\r\n([^\r]+)/)?.[1],
        magic: text.includes('filename="design.vp3"') ? 'vp3' : undefined,
        parts: design.objects.length,
        sewn: design.objects.every((o: { sewn?: { data: number[] } }) => o.sewn!.data.length > 30),
      };
      await r.fulfill({ json: { job_id: 'job-123' } });
    });
    await page.route('**/preview/**', (r) => r.fulfill({ contentType: 'text/html', body: '<h1>Preview page</h1>' }));
    await openSample(page);
    await page.getByRole('button', { name: 'Export' }).click();
    const dialog = page.getByRole('dialog', { name: 'Export design' });
    await expect(dialog.getByText('Your machine', { exact: true })).toBeVisible();
    await expect(dialog.getByText(/Ready for your Brother/)).toBeVisible();
    await dialog.getByRole('group', { name: 'File format' }).getByRole('button', { name: /^DST/ }).click();
    await expect(dialog.getByText(/does not store thread colors/)).toBeVisible();
    await dialog.getByRole('group', { name: 'File format' }).getByRole('button', { name: /^PES/ }).click();
    const sheet = page.waitForEvent('download');
    await dialog.getByRole('button', { name: 'Continue to download PES' }).click();
    expect((await sheet).suggestedFilename()).toBe('harbor-club-badge-color-sheet.pdf');
    await page.waitForURL(/\/preview\/job-123$/);
    expect(sent).toEqual({ format: 'pes', name: 'harbor-club-badge', magic: 'vp3', parts: 4, sewn: true });
  });

  test('a design too big for the hoop is split into hoopings, and VP3, XXX and HUS are under More formats', async ({ page }) => {
    await page.route('**/studio-config', (r) => r.fulfill({ json: { apiUrl: '', everythingFree: false } }));
    let body = '';
    await page.route('**/api/studio/export', async (r) => {
      body = (r.request().postDataBuffer() ?? Buffer.alloc(0)).toString('latin1');
      await r.fulfill({ json: { job_id: 'job-9' } });
    });
    await page.route('**/preview/**', (r) => r.fulfill({ contentType: 'text/html', body: '<h1>Preview page</h1>' }));
    await openSample(page);
    // The cap frame is 60 mm tall: the badge no longer fits.
    await page.locator('#hoop').selectOption('cap-130x60');
    await page.getByRole('button', { name: 'Export' }).click();
    const dialog = page.getByRole('dialog', { name: 'Export design' });
    const formats = dialog.getByRole('group', { name: 'File format' });
    await expect(formats.getByRole('button', { name: /^HUS/ })).toHaveCount(0);
    await dialog.getByRole('button', { name: 'More formats (VP3, XXX, HUS)' }).click();
    await formats.getByRole('button', { name: /^HUS/ }).click();
    await expect(dialog.getByRole('status')).toContainText(/\d+ hoopings/);
    const n = Number((await dialog.getByRole('status').innerText()).match(/(\d+) hoopings/)![1]);
    expect(n).toBeGreaterThan(1);
    await dialog.getByLabel('Also download a printable color sheet (PDF)').uncheck();
    await dialog.getByRole('button', { name: `Continue to download ${n} HUS hoopings` }).click();
    await page.waitForURL(/\/preview\/job-9$/);
    expect(body).toMatch(/name="output_format"\r\n\r\nhus/);
    expect(body).toContain('filename="design.hus"');
    expect(body.match(/name="hooping"; filename/g)).toHaveLength(n);
    expect(body.match(/name="hooping_hus"; filename/g)).toHaveLength(n);
  });

  test('thread brands: switching the chart matches every thread, and a thread can be found and saved to My threads', async ({ page }) => {
    await openSample(page);
    await page.locator('#chart').selectOption('isacord');
    await expect(page.getByText(/Matched 2 threads to the closest Isacord colors/)).toBeVisible();
    await page.locator('.thread-chip').first().dblclick();
    const editor = page.getByRole('dialog', { name: /Edit thread/ });
    await expect(editor.getByLabel(/Isacord #/)).not.toHaveValue('');
    await editor.getByLabel('Find a thread').fill('black');
    const swatches = editor.getByRole('group', { name: /Thread colors/ }).getByRole('button');
    await expect(swatches.first()).toHaveAttribute('aria-label', /black/i);
    await swatches.first().click();
    await editor.getByRole('button', { name: '☆ Add to my threads' }).click();
    await expect(editor.getByRole('button', { name: '★ In my threads (remove)' })).toBeVisible();
    await editor.getByLabel('Find a thread').fill('');
    await editor.getByRole('button', { name: /My threads/ }).click();
    await expect(swatches).toHaveCount(1);
  });

  test('simulates the stitch-out', async ({ page }) => {
    await openSample(page);
    await page.getByRole('button', { name: 'Simulate' }).click();
    await expect(page.getByRole('region', { name: 'Simulator controls' })).toBeVisible();
    await expect(page.getByText('Editing paused while simulating')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Select (V)' })).toBeDisabled();
    await page.getByRole('button', { name: 'Pause' }).click();
    await page.getByLabel('Stitch position').fill('4000');
    await expect(page.locator('.sim-count')).toContainText('4,000 /');
    await expect(page.locator('.sim-color')).toContainText('Color 2 of 2 · Gold');
    await page.getByRole('group', { name: 'Speed' }).getByRole('button', { name: '20×' }).click();
    await page.getByRole('button', { name: 'Jump to next color' }).click();
    await page.getByRole('button', { name: 'Restart' }).click();
    await expect(page.locator('.sim-color')).toContainText('Color 1 of 2');
    await page.getByRole('button', { name: 'Close simulator' }).click();
    await expect(page.getByRole('region', { name: 'Simulator controls' })).toHaveCount(0);
  });

  test('warns when the design is outside the hoop and scales it to fit', async ({ page }) => {
    await openSample(page);
    await page.getByLabel('Hoop', { exact: true }).selectOption('100x100');
    await page.keyboard.press('ControlOrMeta+a');
    const width = page.getByLabel('Width in mm');
    await width.fill('110');
    await width.press('Enter');
    await expect(page.getByRole('button', { name: /warning/ })).toBeVisible();
    await expect(page.getByRole('alert').filter({ hasText: /this hoop allows 100 mm/ })).toBeVisible();
    await page.getByRole('button', { name: /warning/ }).click();
    await expect(page.getByRole('dialog').getByText('Outside the hoop')).toBeVisible();
    await page.getByRole('button', { name: 'Scale to fit', exact: true }).click();
    await expect(page.getByRole('button', { name: 'No warnings' })).toBeVisible();
  });

  test('sets an entry point from the Advanced panel', async ({ page }) => {
    await openSample(page);
    await page.locator('.row', { hasText: 'Star' }).click();
    await page.getByRole('button', { name: /Advanced/ }).click();
    await page.locator('.prop-line', { hasText: 'Entry point' }).getByRole('button', { name: 'Set' }).click();
    await expect(page.getByText(/Click to set the entry point/)).toBeVisible();
    const box = (await page.locator('.overlay-layer').boundingBox())!;
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await expect(page.locator('.prop-line', { hasText: 'Entry point' })).toContainText('0.0, 0.0');
    await expect(page.locator('.overlay-layer text', { hasText: 'Start' })).toBeVisible();
    await page.locator('.prop-line', { hasText: 'Entry point' }).getByRole('button', { name: 'Clear' }).click();
    await expect(page.locator('.prop-line', { hasText: 'Entry point' })).toContainText('Auto');
  });

  test('an imported image opens the tracer: trace in colors/threshold, or use it as a backdrop', async ({ page }) => {
    await openSample(page);
    const png = makePng(80, 80, (x, y) => (x > 15 && x < 65 && y > 15 && y < 65 ? [200, 30, 40] : y > 70 && x > 10 && x < 70 ? [30, 50, 160] : [255, 255, 255]));
    await page.getByRole('button', { name: 'Design menu' }).click();
    await chooseFile(page, () => page.getByRole('menuitem', { name: /Import artwork/ }).click(), { name: 'art.png', mimeType: 'image/png', buffer: png });
    const dialog = page.getByRole('dialog', { name: 'Trace image' });
    await expect(dialog.getByText(/\d+ objects: \d+ fills?, \d+ satin/)).toBeVisible();
    // Only real colors: white (background), red and blue.
    await expect(dialog.locator('.ad-palette .swatch-dot')).toHaveCount(3);
    // Threshold mode with automatic contrast, then a manual cut-off.
    await dialog.getByRole('group', { name: 'Trace mode' }).getByRole('button', { name: 'Threshold' }).click();
    await expect(dialog.getByRole('button', { name: 'Auto contrast ✓' })).toBeVisible();
    const t = dialog.getByLabel('Threshold gray level');
    await t.fill('200');
    await t.press('Enter');
    await expect(dialog.getByRole('button', { name: 'Auto contrast', exact: true })).toBeVisible();
    // Use the image as a backdrop instead.
    await dialog.getByRole('button', { name: 'Use as backdrop' }).click();
    const panel = page.getByRole('region', { name: 'Backdrop' });
    await expect(panel).toBeVisible();
    await panel.getByRole('button', { name: 'Hidden' }).or(panel.getByRole('button', { name: 'Visible' })).first().click();
    // Trace from the backdrop panel and keep the backdrop.
    await panel.getByRole('button', { name: 'Trace…' }).click();
    await expect(dialog.getByText(/\d+ objects: /)).toBeVisible();
    await dialog.getByLabel('Keep the image as a backdrop').check();
    await dialog.getByRole('button', { name: /^Add \d+ objects/ }).click();
    await expect(page.locator('.row', { hasText: /Red fill/ })).toBeVisible();
    await expect(panel).toBeVisible();
    await panel.getByRole('button', { name: 'Remove' }).click();
    await expect(panel).toHaveCount(0);
  });

  test('a transparent PNG: transparency is background, white inside the artwork is stitched', async ({ page }) => {
    await openSample(page);
    // Transparent canvas, black disk, white square.
    const png = makePng(120, 120, (x, y) =>
      (x - 35) ** 2 + (y - 60) ** 2 <= 25 * 25 ? [10, 10, 10, 255] : x >= 75 && x <= 110 && y >= 40 && y <= 80 ? [255, 255, 255, 255] : [0, 0, 0, 0],
    );
    await page.getByRole('button', { name: 'Import (I)' }).click();
    await chooseFile(page, () => page.getByRole('menu', { name: 'Import' }).getByRole('menuitem', { name: /Image/ }).click(), {
      name: 'logo.png',
      mimeType: 'image/png',
      buffer: png,
    });
    const dialog = page.getByRole('dialog', { name: 'Trace image' });
    await expect(dialog.getByText('Transparent areas are not stitched.')).toBeVisible();
    await expect(dialog.getByText(/^2 objects: /)).toBeVisible();
    await expect(dialog.locator('.ad-palette .swatch-dot.removed')).toHaveCount(0);
    await dialog.getByRole('button', { name: /^Add 2 objects/ }).click();
    await expect(page.locator('.row', { hasText: /^White/ }).or(page.locator('.row', { hasText: /White/ }))).toHaveCount(1);
  });

  test('the tool rail Import item imports SVG directly or opens the tracer for images', async ({ page }) => {
    await openSample(page);
    await page.getByRole('button', { name: 'Import (I)' }).click();
    const menu = page.getByRole('menu', { name: 'Import' });
    await chooseFile(page, () => menu.getByRole('menuitem', { name: /SVG artwork/ }).click(), {
      name: 'logo.svg',
      mimeType: 'image/svg+xml',
      buffer: Buffer.from(LOGO_SVG),
    });
    await expect(page.locator('.row', { hasText: 'Stripe' })).toBeVisible();
    await page.keyboard.press('i');
    await expect(menu).toBeVisible();
    const png = makePng(40, 40, (x) => (x < 20 ? [0, 0, 0] : [255, 255, 255]));
    await chooseFile(page, () => menu.getByRole('menuitem', { name: /Image/ }).click(), { name: 'a.png', mimeType: 'image/png', buffer: png });
    await expect(page.getByRole('dialog', { name: 'Trace image' })).toBeVisible();
  });
});

test.describe('saving and opening .xtatami files', () => {
  test('falls back to a download, and the file opens again with all its objects', async ({ page }) => {
    await withoutFilePickers(page);
    await openSample(page);
    const dl = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Save' }).click();
    const file = await dl;
    expect(file.suggestedFilename()).toBe('harbor-club-badge.xtatami');
    await expect(page.getByText('Downloaded harbor-club-badge.xtatami')).toBeVisible();
    const buffer = readFileSync(await file.path());

    await page.goto('/');
    await chooseFile(page, () => page.getByRole('button', { name: 'Open file' }).click(), { name: 'harbor-club-badge.xtatami', mimeType: '', buffer });
    await page.waitForURL(/#\/design\//);
    await expect(page.locator('.seq-list .row')).toHaveCount(4);
    await expect(page.locator('.name-btn')).toHaveText('Harbor Club Badge');
    await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  });

  test('saves through the save picker and writes back without asking again', async ({ page }) => {
    await page.addInitScript(() => {
      const w = window as unknown as Record<string, unknown>;
      w.__writes = [] as string[];
      w.__picks = 0;
      w.showSaveFilePicker = async () => {
        w.__picks = (w.__picks as number) + 1;
        return {
          name: 'mine.xtatami',
          getFile: async () => new File([], 'mine.xtatami'),
          createWritable: async () => ({
            write: async (b: Blob) => void (w.__writes as string[]).push(await b.text()),
            close: async () => {},
          }),
        };
      };
    });
    await openSample(page);
    await page.keyboard.press('ControlOrMeta+s');
    await expect(page.getByText('Saved to mine.xtatami')).toBeVisible();
    await page.getByRole('button', { name: 'Save' }).click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { __writes: string[] }).__writes.length)).toBe(2);
    expect(await page.evaluate(() => (window as unknown as { __picks: number }).__picks)).toBe(1);
    const saved = JSON.parse(await page.evaluate(() => (window as unknown as { __writes: string[] }).__writes[1]));
    expect(saved.format).toBe('tatami-project');
    expect(saved.objects).toHaveLength(4);
  });
});

test('arrange: group, flip, align and arranged copies', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').first().click();
  const arrange = page.getByRole('region', { name: 'Arrange' }).or(page.locator('section.arrange'));
  await expect(arrange).toBeVisible();
  await page.getByRole('button', { name: 'Flip horizontally' }).click();
  await page.getByRole('button', { name: 'Align left' }).click();
  await page.getByRole('button', { name: /Copies and backgrounds/ }).click();
  await page.getByRole('button', { name: 'Copy around a circle' }).click();
  await expect(page.locator('.seq-list .row')).toHaveCount(9);
  await page.keyboard.press('ControlOrMeta+g');
  await expect(page.getByRole('button', { name: 'Ungroup (⇧⌘G)' })).toBeVisible();
  await page.getByRole('button', { name: 'Copy in a grid' }).click();
  await expect(page.locator('.seq-list .row')).toHaveCount(9 + 6 * 5);
  await page.keyboard.press('ControlOrMeta+z');
  await expect(page.locator('.seq-list .row')).toHaveCount(9);
});

test('run objects can use decorative styles (candlewick shows knot settings)', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').filter({ hasText: 'Inner ring' }).click();
  const before = await stitchTotal(page);
  await page.getByLabel('Style', { exact: true }).selectOption('candlewick');
  await expect(page.getByLabel('Knot spacing', { exact: false }).first()).toBeVisible();
  await expect.poll(() => stitchTotal(page)).toBeGreaterThan(before);
  await page.getByLabel('Style', { exact: true }).selectOption('chain');
  await expect(page.getByLabel('Knot spacing', { exact: false })).toHaveCount(0);
  await expect(page.getByLabel(/Stitch width/).first()).toBeVisible();
});

test('fill patterns: radial, net and random shift', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').filter({ hasText: 'Badge fill' }).click();
  await expect(page.getByLabel('Random shift')).toBeVisible();
  const before = await stitchTotal(page);
  await page.getByLabel('Pattern', { exact: true }).selectOption('radial');
  await expect(page.locator('[data-pattern="radial"]')).toHaveCount(1);
  await expect(page.getByLabel('Angle in degrees')).toHaveCount(0);
  await expect.poll(() => stitchTotal(page)).not.toBe(before);
  await page.getByLabel('Pattern', { exact: true }).selectOption('net');
  await expect(page.getByLabel('Pattern spacing in millimetres')).toBeVisible();
  await expect(page.getByLabel('Random shift')).toHaveCount(0);
  await expect.poll(() => stitchTotal(page)).toBeLessThan(before);
});

test('motif fills and motif runs use the motif library', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').filter({ hasText: 'Badge fill' }).click();
  await page.getByLabel('Pattern', { exact: true }).selectOption('motif');
  await page.getByRole('radio', { name: 'Heart' }).click();
  await expect(page.getByRole('radio', { name: 'Heart' })).toHaveAttribute('aria-checked', 'true');
  await expect(page.getByLabel('Motif row gap in millimetres')).toBeVisible();
  await expect(page.locator('[data-pattern="motif"]')).toHaveCount(1);
  await page.locator('.seq-list .row').filter({ hasText: 'Inner ring' }).click();
  const before = await stitchTotal(page);
  await page.getByLabel('Style', { exact: true }).selectOption('motif');
  await page.getByRole('radio', { name: 'Scallop' }).click();
  await expect(page.getByLabel('Motif size in millimetres')).toBeVisible();
  await expect.poll(() => stitchTotal(page)).not.toBe(before);
});

test('quilting: stipple fill, echo lines and a background around the design', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').filter({ hasText: 'Star' }).click();
  await page.getByLabel('Pattern', { exact: true }).selectOption('stipple');
  await expect(page.getByLabel('Angle in degrees')).toHaveCount(0);
  await page.getByRole('button', { name: 'New meander' }).click();
  await page.getByRole('button', { name: /Copies and backgrounds/ }).click();
  await page.getByRole('button', { name: 'Add echo lines' }).click();
  await expect(page.locator('.seq-list .row').filter({ hasText: 'Echo' })).toHaveCount(1);
  await page.keyboard.press('ControlOrMeta+a');
  await page.getByLabel('Background pattern').selectOption('echo');
  await page.getByRole('button', { name: 'Fill the hoop around the selection' }).click();
  await expect(page.locator('.seq-list .row').first()).toContainText('Background (echo)');
  await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
});

test('region to line turns a fill into a spiral run line', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').filter({ hasText: 'Star' }).click();
  await page.getByRole('button', { name: /^Advanced/ }).click();
  await page.getByRole('button', { name: 'Region to line (spiral)' }).click();
  await expect(page.locator('.seq-list .row').filter({ hasText: 'Star line' })).toHaveCount(1);
  await expect(page.getByLabel('Style', { exact: true })).toBeVisible();
  await page.getByLabel('Style', { exact: true }).selectOption('chain');
});

test('removing hidden stitches is a design setting', async ({ page }) => {
  await openSample(page);
  const sw = page.getByRole('switch', { name: 'Remove hidden stitches' });
  await expect(sw).toHaveAttribute('aria-checked', 'false');
  const before = await stitchTotal(page);
  await sw.click();
  await expect(sw).toHaveAttribute('aria-checked', 'true');
  await expect.poll(() => stitchTotal(page)).not.toBe(before);
});

test('appliqué: tack-down and cover choices, cut file in the panel and at export', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').filter({ hasText: 'Star' }).click();
  await page.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Appliqué' }).click();
  await page.getByLabel('Tack-down').selectOption('zigzag');
  await page.getByLabel('Cover', { exact: true }).selectOption('e');
  await expect(page.getByLabel('Satin spacing in millimetres')).toHaveCount(0);
  const cut = page.getByRole('group', { name: 'Cut file' });
  for (const [k, file] of [['SVG', 'star-cut.svg'], ['DXF', 'star-cut.dxf'], ['PLT', 'star-cut.plt'], ['Mirrored PDF', 'star-pieces-mirrored.pdf']]) {
    const dl = page.waitForEvent('download');
    await cut.getByRole('button', { name: k, exact: true }).click();
    expect((await dl).suggestedFilename()).toBe(file);
  }
  // One stop for a pre-cut piece, a fabric colour, and a machine stop on another object.
  await page.getByLabel('Stops', { exact: true }).selectOption('precut');
  await page.getByLabel('Appliqué fabric color').fill('#3366cc');
  await expect(page.getByLabel('Appliqué fabric color')).toHaveValue('#3366cc');
  await page.getByRole('button', { name: 'Export' }).click();
  await expect(page.getByLabel('Appliqué cut file (SVG)')).toBeChecked();
});

test('laydown under the design and a machine stop without a colour change', async ({ page }) => {
  await openSample(page);
  const rows = await page.locator('.seq-list .row').count();
  await page.getByRole('button', { name: 'What to use with this fabric' }).click();
  await page.getByRole('button', { name: 'Add laydown under the design' }).click();
  await expect(page.locator('.seq-list .row')).toHaveCount(rows + 1);
  await expect(page.locator('.seq-list .row').first()).toContainText('Laydown');
  await page.getByRole('button', { name: 'Advanced' }).click();
  const stop = page.getByRole('button', { name: 'Stop before', exact: true });
  await stop.click();
  await expect(stop).toHaveAttribute('aria-pressed', 'true');
});

test('advanced: slant and bend a shape, save a style and apply it, shortest stitch, trim distance', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row', { hasText: 'Star' }).click();
  // The star's arms lean right, so its middle moves right (its bottom stays put).
  const xpos = async () => Number((await page.getByLabel(/^Horizontal position in mm/).inputValue()).replace(',', '.'));
  const before = await xpos();
  await page.getByRole('button', { name: /Slant and envelope/ }).click();
  await page.getByRole('button', { name: 'Lean', exact: true }).click();
  await expect.poll(xpos).toBeGreaterThan(before + 1);
  await page.getByRole('button', { name: 'Bend', exact: true }).click();
  await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  // Save the star's settings as a style, then give them to the badge fill.
  await page.getByRole('button', { name: /^Advanced/ }).click();
  await page.getByLabel('Shortest stitch (shorter ones merge into the next)').fill('1');
  await page.getByLabel('Shortest stitch (shorter ones merge into the next)').press('Enter');
  await page.getByRole('button', { name: 'Save these settings as a style' }).click();
  await page.getByLabel('Style name').fill('Star fill');
  await page.getByRole('button', { name: 'Save style' }).click();
  await expect(page.getByText('Saved the style “Star fill”.')).toBeVisible();
  await page.locator('.seq-list .row', { hasText: 'Badge fill' }).click();
  await page.locator('#savedstyle').selectOption('Star fill');
  await expect(page.getByText('Applied the style “Star fill”.')).toBeVisible();
  await expect(page.getByLabel('Shortest stitch (shorter ones merge into the next)')).toHaveValue(/^1(\.0)?$/);
  // Trim distance lives in the Design settings.
  await page.keyboard.press('Escape');
  await page.getByLabel('Cut the thread on jumps longer than').fill('10');
  await page.getByLabel('Cut the thread on jumps longer than').press('Enter');
  await expect(page.getByLabel('Cut the thread on jumps longer than')).toHaveValue(/^10(\.0)?$/);
});

test('the tracer can turn an image into cross stitch', async ({ page }) => {
  await openSample(page);
  const png = makePng(80, 80, (x, y) => (x > 15 && x < 65 && y > 15 && y < 65 ? [200, 30, 40] : [255, 255, 255]));
  await page.getByRole('button', { name: 'Design menu' }).click();
  await chooseFile(page, () => page.getByRole('menuitem', { name: /Import artwork/ }).click(), { name: 'art.png', mimeType: 'image/png', buffer: png });
  const dialog = page.getByRole('dialog', { name: 'Trace image' });
  await dialog.getByRole('group', { name: 'Trace mode' }).getByRole('button', { name: 'Cross stitch' }).click();
  await expect(dialog.getByText('1 colors of cross stitch.')).toBeVisible();
  await dialog.getByLabel('Cross size in millimetres').fill('3');
  await dialog.getByLabel('Cross size in millimetres').press('Enter');
  await dialog.getByRole('button', { name: /^Add 1 objects/ }).click();
  await page.locator('.seq-list .row', { hasText: 'cross stitch' }).click();
  await expect(page.getByLabel('Pattern', { exact: true })).toHaveValue('x-stitch');
  await expect(page.getByLabel('Cross stitch cell size in millimetres')).toHaveValue('3.0');
});

test('the tracer can clean up a picture first: leave a color out, crop and erase', async ({ page }) => {
  await openSample(page);
  const png = makePng(80, 80, (x, y) => (y > 20 && y < 60 && x > 8 && x < 36 ? [210, 30, 40] : y > 20 && y < 60 && x > 44 && x < 72 ? [30, 60, 200] : [255, 255, 255]));
  await page.getByRole('button', { name: 'Design menu' }).click();
  await chooseFile(page, () => page.getByRole('menuitem', { name: /Import artwork/ }).click(), { name: 'art.png', mimeType: 'image/png', buffer: png });
  const dialog = page.getByRole('dialog', { name: 'Trace image' });
  const addBtn = dialog.getByRole('button', { name: /^Add \d+ objects/ });
  const count = async () => parseInt(((await addBtn.textContent()) ?? '').match(/\d+/)![0], 10);
  await expect(dialog.getByText(/\d+ objects: /)).toBeVisible();
  await dialog.getByLabel('Number of colors').fill('3');
  await dialog.getByLabel('Number of colors').press('Enter');
  await expect.poll(count).toBe(2);
  // Leave the blue out.
  const colors = dialog.getByRole('group', { name: 'Colors found' });
  const labels = await colors.getByRole('button').evaluateAll((els) => els.map((e) => e.getAttribute('aria-label') ?? ''));
  const blueness = (l: string) => {
    const h = l.match(/#([0-9A-F]{6})/i)![1];
    return parseInt(h.slice(4, 6), 16) - parseInt(h.slice(0, 2), 16);
  };
  const blue = labels.reduce((best, l, i) => (blueness(l) > blueness(labels[best]) ? i : best), 0);
  await colors.getByRole('button').nth(blue).click();
  await dialog.getByRole('button', { name: 'Leave it out' }).click();
  await expect.poll(count).toBe(1);
  // Crop to the left half, then erase across the middle.
  await dialog.getByRole('button', { name: 'Clean up picture' }).click();
  const layer = dialog.getByRole('application', { name: 'Drag to crop the picture' });
  const box = (await layer.boundingBox())!;
  const s = Math.min(box.width, box.height);
  const ox = box.x + (box.width - s) / 2;
  const oy = box.y + (box.height - s) / 2;
  await page.mouse.move(ox + s * 0.02, oy + s * 0.02);
  await page.mouse.down();
  await page.mouse.move(ox + s * 0.5, oy + s * 0.98, { steps: 4 });
  await page.mouse.up();
  await expect(dialog.getByRole('button', { name: 'Undo' })).toBeEnabled();
  await dialog.getByRole('group', { name: 'Clean-up tool' }).getByRole('button', { name: 'Eraser' }).click();
  await dialog.getByRole('button', { name: 'Done' }).click();
  await expect.poll(count).toBe(1);
  await addBtn.click();
  await expect(page.getByText(/Added 1 objects/)).toBeVisible();
});

test('the tracer can make a photo stitch in color or mono', async ({ page }) => {
  await openSample(page);
  const png = makePng(80, 80, (x, y) => [Math.round((x / 79) * 255), 80, Math.round((y / 79) * 255)]);
  await page.getByRole('button', { name: 'Design menu' }).click();
  await chooseFile(page, () => page.getByRole('menuitem', { name: /Import artwork/ }).click(), { name: 'photo.png', mimeType: 'image/png', buffer: png });
  const dialog = page.getByRole('dialog', { name: 'Trace image' });
  await dialog.getByRole('group', { name: 'Trace mode' }).getByRole('button', { name: 'Photo' }).click();
  await expect(dialog.getByText(/\d+ photo layers\./)).toBeVisible();
  await dialog.getByRole('group', { name: 'Photo style' }).getByRole('button', { name: 'Mono' }).click();
  await expect(dialog.getByText('1 photo layers.')).toBeVisible();
  await dialog.getByRole('button', { name: /^Add 1 objects/ }).click();
  await expect(page.locator('.seq-list .row', { hasText: 'Photo ·' })).toHaveCount(1);
});

test('the tracer can make a one-line photo and a photo flash with a frame', async ({ page }) => {
  await openSample(page);
  const png = makePng(80, 80, (x, y) => {
    const v = Math.min(255, Math.round((Math.hypot(x - 40, y - 40) / 40) * 255));
    return [v, v, v];
  });
  await page.getByRole('button', { name: 'Design menu' }).click();
  await chooseFile(page, () => page.getByRole('menuitem', { name: /Import artwork/ }).click(), { name: 'photo.png', mimeType: 'image/png', buffer: png });
  const dialog = page.getByRole('dialog', { name: 'Trace image' });
  await dialog.getByRole('group', { name: 'Trace mode' }).getByRole('button', { name: 'Photo' }).click();
  await dialog.getByRole('group', { name: 'Photo style' }).getByRole('button', { name: 'One line' }).click();
  await expect(dialog.getByText(/One line, [\d,]+ stitches\./)).toBeVisible();
  await dialog.getByRole('group', { name: 'Photo style' }).getByRole('button', { name: 'Flash' }).click();
  await dialog.getByRole('group', { name: 'Flash shape' }).getByRole('button', { name: 'Circle' }).click();
  await expect(dialog.getByText('2 photo layers.')).toBeVisible();
  await dialog.getByRole('switch', { name: 'Frame' }).click();
  await expect(dialog.getByText('1 photo layers.')).toBeVisible();
  await dialog.getByRole('switch', { name: 'Frame' }).click();
  await dialog.getByRole('button', { name: /^Add 2 objects/ }).click();
  await expect(page.locator('.seq-list .row', { hasText: 'Photo flash' })).toHaveCount(1);
  await expect(page.locator('.seq-list .row', { hasText: 'Frame' })).toHaveCount(1);
});

test('free-standing lace: fabric choice and a warning for loose parts', async ({ page }) => {
  await openSample(page);
  await page.getByRole('region', { name: 'Design' }).getByLabel('Fabric', { exact: true }).selectOption('lace');
  await expect(page.getByRole('button', { name: 'No warnings' })).toBeVisible();
  // Move the star far away from the rest: it no longer touches anything.
  await page.locator('.seq-list .row').filter({ hasText: 'Star' }).click();
  await page.getByRole('button', { name: 'Align right' }).click();
  await page.getByRole('button', { name: 'Align top' }).click();
  await page.getByRole('button', { name: /\d+ warnings?/ }).click();
  await expect(page.getByRole('dialog').getByText('Lace not connected')).toBeVisible();
});

test('the design library adds ready-made shapes', async ({ page }) => {
  await openSample(page);
  await page.getByRole('button', { name: 'Import (I)' }).click();
  await page.getByRole('menu', { name: 'Import' }).getByRole('menuitem', { name: /Design library/ }).click();
  const dialog = page.getByRole('dialog', { name: 'Design library' });
  await dialog.getByRole('group', { name: 'Category' }).getByRole('button', { name: 'Frames' }).click();
  await dialog.getByRole('listitem', { name: 'Add Scallop frame' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('.seq-list .row')).toHaveCount(5);
});

test('warns about needle break risk, with what to do', async ({ page }) => {
  await openSample(page);
  await expect(page.getByRole('button', { name: 'No warnings' })).toBeVisible();
  await page.locator('.seq-list .row').filter({ hasText: 'Inner ring' }).click();
  await page.getByLabel('Style', { exact: true }).selectOption('candlewick');
  await page.getByRole('button', { name: /\d+ warnings?/ }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText('Needle break risk')).toBeVisible();
  await expect(dialog.getByText(/Space knots or ties further apart/)).toBeVisible();
});

test('several fills selected together share one angle (panel and canvas knob)', async ({ page }) => {
  await openSample(page);
  await page.locator('.seq-list .row').filter({ hasText: 'Badge fill' }).click();
  await page.locator('.seq-list .row').filter({ hasText: 'Star' }).click({ modifiers: ['Shift'] });
  await expect(page.getByText('2 objects')).toBeVisible();
  await expect(page.locator('[data-handle="angle"]')).toHaveCount(1);
  const angle = page.getByLabel('Angle in degrees');
  await angle.fill('90');
  await angle.press('Enter');
  await page.locator('.seq-list .row').filter({ hasText: 'Star' }).click();
  await expect(page.getByLabel('Angle in degrees')).toHaveValue('90');
  await page.locator('.seq-list .row').filter({ hasText: 'Badge fill' }).click();
  await expect(page.getByLabel('Angle in degrees')).toHaveValue('90');
});

test('the simulator closes itself when playback finishes', async ({ page }) => {
  await openSample(page);
  await page.getByRole('button', { name: 'Simulate' }).click();
  const bar = page.getByRole('region', { name: 'Simulator controls' });
  await expect(bar).toBeVisible();
  await bar.getByRole('group', { name: 'Speed' }).getByRole('button', { name: '20×' }).click();
  // Skip almost to the end, then let it play out.
  const scrub = bar.getByLabel('Stitch position');
  const total = Number(await scrub.getAttribute('max'));
  await scrub.fill(String(total - 50));
  await bar.getByRole('button', { name: 'Play' }).click();
  await expect(bar).toHaveCount(0, { timeout: 15000 });
  await expect(page.getByRole('button', { name: 'Simulate' })).toBeVisible();
});

test('scrubbing to the end does not close the simulator', async ({ page }) => {
  await openSample(page);
  await page.getByRole('button', { name: 'Simulate' }).click();
  const bar = page.getByRole('region', { name: 'Simulator controls' });
  const scrub = bar.getByLabel('Stitch position');
  await scrub.fill(await scrub.getAttribute('max') as string);
  await page.waitForTimeout(1500);
  await expect(bar).toBeVisible();
});

test('a new thread color comes from the chart\'s real thread colors, and keeps a thread number on another chart', async ({ page }) => {
  await openSample(page);
  await page.getByRole('button', { name: 'Add thread color' }).click();
  const dlg = page.getByRole('dialog', { name: /Edit thread/ });
  const grid = dlg.getByRole('group', { name: /Thread colors \(\d+\)/ });
  // The sample uses the Madeira Rayon chart: 357 colors, each with its Madeira number.
  await expect(grid.getByRole('button')).toHaveCount(357);
  await dlg.getByLabel('Find a thread').fill('1000');
  await grid.getByRole('button', { name: /\(Madeira Rayon 1000\)/ }).click();
  await expect(dlg.getByLabel(/Madeira Rayon #/)).toHaveValue('1000');
  await dlg.getByRole('button', { name: 'Done' }).click();
  // On the Brother chart every thread is matched to the nearest Brother color and number.
  await page.locator('#chart').selectOption('brother');
  await page.locator('.thread-chip').nth(2).dblclick();
  await expect(page.getByRole('dialog', { name: /Edit thread/ }).getByLabel(/Brother #/)).not.toHaveValue('');
});

test('the design menu prints a worksheet and a life-size template, and saves a picture', async ({ page }) => {
  await openSample(page);
  const menu = page.getByRole('button', { name: 'Design menu' });
  for (const [item, file] of [
    ['Print worksheet (PDF)', 'harbor-club-badge-worksheet.pdf'],
    ['Print life-size template (PDF)', 'harbor-club-badge-template.pdf'],
    ['Save picture (PNG)', 'harbor-club-badge.png'],
  ] as const) {
    await menu.click();
    const dl = page.waitForEvent('download');
    await page.getByRole('menuitem', { name: item }).click();
    expect((await dl).suggestedFilename()).toBe(file);
  }
});

test('shows one color at a time, copies stitch settings and shortens jumps', async ({ page }) => {
  await openSample(page);
  const seq = page.getByRole('region', { name: 'Sequence' });
  // One color: the others leave the canvas and can't be clicked.
  await seq.getByRole('button', { name: 'Only this' }).nth(1).click();
  await expect(page.locator('.solo-chip')).toContainText('Showing color 2 of 2');
  await page.locator('.solo-chip').getByRole('button', { name: 'Show all' }).click();
  await expect(page.locator('.solo-chip')).toHaveCount(0);

  // Copy the badge fill's settings onto the star.
  await page.locator('.row', { hasText: 'Badge fill' }).click();
  const props = page.getByRole('region', { name: 'Properties' });
  await props.getByRole('button', { name: /Copy stitch settings/ }).click();
  await page.locator('.row', { hasText: 'Star' }).click();
  const angle = page.getByLabel('Angle in degrees');
  await angle.fill('120');
  await angle.press('Enter');
  await props.getByRole('button', { name: /Paste stitch settings/ }).click();
  await expect(angle).toHaveValue('45');

  await seq.getByRole('button', { name: 'Shorten jumps' }).click();
  await expect(page.locator('.toast').last()).toContainText(/jumps/i);
});

test('density map, turning the hoop and DXF drawings', async ({ page }) => {
  await openSample(page);
  const menu = page.getByRole('button', { name: 'Design menu' });
  await menu.click();
  await page.getByRole('menuitem', { name: 'Density map' }).click();
  const dlg = page.getByRole('dialog', { name: 'Density map' });
  await expect(dlg.getByRole('img', { name: 'Density map of the design' })).toBeVisible();
  await expect(dlg.getByRole('status')).toContainText(/dense|density|evenly/i);
  await page.keyboard.press('Escape');

  // Turn the hoop: width and height swap, and turning back restores them.
  const turn = page.getByRole('button', { name: 'Turn the hoop 90°' });
  await turn.click();
  await expect(page.getByRole('button', { name: /Hoop turned 90°/ })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: /Hoop turned 90°/ }).click();
  await expect(turn).toHaveAttribute('aria-pressed', 'false');

  // A DXF drawing: a closed square and a circle become fills, a line becomes a run.
  const dxf = [
    '0', 'SECTION', '2', 'HEADER', '9', '$INSUNITS', '70', '4', '0', 'ENDSEC',
    '0', 'SECTION', '2', 'ENTITIES',
    '0', 'LWPOLYLINE', '90', '4', '70', '1', '10', '0', '20', '0', '10', '30', '20', '0', '10', '30', '20', '30', '10', '0', '20', '30',
    '0', 'CIRCLE', '62', '1', '10', '50', '20', '15', '40', '10',
    '0', 'LINE', '10', '0', '20', '40', '11', '60', '21', '40',
    '0', 'ENDSEC', '0', 'EOF',
  ].join('\n');
  await menu.click();
  await chooseFile(page, () => page.getByRole('menuitem', { name: /Import artwork/ }).click(), { name: 'plate.dxf', mimeType: 'application/dxf', buffer: Buffer.from(dxf) });
  await expect(page.locator('.toast').last()).toContainText('Imported 3 objects from plate.dxf');
});
