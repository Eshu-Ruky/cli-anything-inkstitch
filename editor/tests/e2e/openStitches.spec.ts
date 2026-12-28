import { expect, test, type Page } from '@playwright/test';
import { chooseFile, makePng, openSample } from './helpers';

const stitchTotal = async (page: Page) => Number((await page.locator('.statusbar .chip').first().innerText()).replace(/[^\d]/g, ''));

async function drag(page: Page, x0: number, y0: number, x1: number, y1: number) {
  await page.mouse.move(x0, y0);
  await page.mouse.down();
  await page.mouse.move(x1, y1, { steps: 6 });
  await page.mouse.up();
}

test.describe('open stitches, cut lines and long hoops', () => {
  test('trapunto opens the rows and drops the underlay', async ({ page }) => {
    await openSample(page);
    await page.locator('.row', { hasText: 'Badge fill' }).click();
    const before = await stitchTotal(page);
    await page.getByRole('switch', { name: 'Trapunto (open rows)' }).click();
    await expect(page.getByLabel('Row spacing in millimetres')).toHaveValue('2.0');
    await expect.poll(() => stitchTotal(page)).toBeLessThan(before - 1500);
    await page.getByRole('switch', { name: 'Trapunto (open rows)' }).click();
    await expect.poll(() => stitchTotal(page)).toBe(before);
  });

  test('a ripple is moved by its center, and put back', async ({ page }) => {
    await openSample(page);
    await page.locator('.row', { hasText: 'Badge fill' }).click();
    await page.locator('#pattern').selectOption('ripple');
    const dot = page.locator('[data-handle="center"]');
    const box = (await dot.boundingBox())!;
    await drag(page, box.x + box.width / 2, box.y + box.height / 2, box.x + 60, box.y - 30);
    await expect(page.getByText('Moved', { exact: true })).toBeVisible();
    const moved = (await dot.boundingBox())!;
    expect(moved.x - box.x).toBeGreaterThan(35);
    await page.getByRole('button', { name: 'Back to the middle' }).click();
    await expect(page.getByText('Drag the dot to move it')).toBeVisible();
  });

  test('knots: one with the shape tool, and a fill of them', async ({ page }) => {
    await openSample(page);
    await page.keyboard.press('u');
    await page.getByRole('group', { name: 'Shape' }).getByRole('button', { name: 'French knot' }).click();
    const box = (await page.locator('.overlay-layer').boundingBox())!;
    await page.mouse.click(box.x + box.width / 2 - 20, box.y + box.height / 2 - 20);
    await expect(page.locator('.row', { hasText: 'French knot' })).toBeVisible();
    await page.keyboard.press('v');
    await page.locator('.row', { hasText: 'Star' }).click();
    await page.locator('#pattern').selectOption('knots');
    await expect(page.getByLabel('Knot size in millimetres')).toBeVisible();
    await expect(page.locator('.statusbar')).toContainText(/[1-9][\d,]* stitches/);
  });

  test('a shape becomes cut lines for four needles', async ({ page }) => {
    await openSample(page);
    await page.locator('.row', { hasText: 'Badge fill' }).click();
    await page.getByRole('button', { name: /Copies and backgrounds/ }).click();
    await page.getByLabel('Bridges in each cut').fill('3');
    await page.getByLabel('Bridges in each cut').press('Enter');
    await page.getByRole('button', { name: 'Cut lines' }).click();
    for (const n of [1, 2, 3, 4]) await expect(page.locator('.thread-chip', { hasText: `Cutting needle ${n}` })).toBeVisible();
    await page.keyboard.press('ControlOrMeta+z');
    await expect(page.locator('.thread-chip', { hasText: 'Cutting needle' })).toHaveCount(0);
  });

  test('a long hoop gives one file for each position', async ({ page }) => {
    await page.route('**/studio-config', (r) => r.fulfill({ json: { apiUrl: '', everythingFree: false } }));
    let body = '';
    await page.route('**/api/studio/export', async (r) => {
      body = (r.request().postDataBuffer() ?? Buffer.alloc(0)).toString('latin1');
      await r.fulfill({ json: { job_id: 'job-9' } });
    });
    await page.route('**/preview/**', (r) => r.fulfill({ contentType: 'text/html', body: '<h1>Preview page</h1>' }));
    await openSample(page);
    await page.locator('#hoop').selectOption('long-100x172');
    // A line down the whole hoop.
    await page.getByRole('button', { name: /^Fit hoop to screen/ }).click();
    const box = (await page.locator('.overlay-layer').boundingBox())!;
    const [cx, cy] = [box.x + box.width / 2, box.y + box.height / 2];
    await page.keyboard.press('u');
    await page.getByRole('group', { name: 'Shape' }).getByRole('button', { name: 'Rectangle' }).click();
    await drag(page, cx - 20, cy - box.height * 0.36, cx + 20, cy + box.height * 0.36);
    await page.getByRole('button', { name: 'Export' }).click();
    const dialog = page.getByRole('dialog', { name: 'Export design' });
    const status = dialog.getByRole('status');
    await expect(status).toContainText(/[23] files, one for each place the hoop clips on/);
    const n = Number((await status.innerText()).match(/(\d) files/)![1]);
    await dialog.getByLabel('Also download a printable color sheet (PDF)').uncheck();
    await dialog.getByRole('button', { name: /^Continue to download/ }).click();
    await page.waitForURL(/\/preview\/job-9$/);
    expect(body.match(/name="hooping"; filename/g)).toHaveLength(n);
  });

  test('the tracer can make a sfumato photo', async ({ page }) => {
    await openSample(page);
    const png = makePng(80, 80, (x, y) => [255 - x * 3, 240 - y * 2, 200 - x * 2]);
    await page.getByRole('button', { name: 'Design menu' }).click();
    await chooseFile(page, () => page.getByRole('menuitem', { name: /Import artwork/ }).click(), { name: 'photo.png', mimeType: 'image/png', buffer: png });
    const dialog = page.getByRole('dialog', { name: 'Trace image' });
    await dialog.getByRole('group', { name: 'Trace mode' }).getByRole('button', { name: 'Photo' }).click();
    await dialog.getByRole('group', { name: 'Photo style' }).getByRole('button', { name: 'Sfumato' }).click();
    await expect(dialog.getByText(/\d threads, [\d,]+ stitches\./)).toBeVisible();
    await dialog.getByRole('button', { name: /^Add \d objects/ }).click();
    await expect(page.locator('.seq-list .row', { hasText: 'Sfumato ·' }).first()).toBeVisible();
  });
});
