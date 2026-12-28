import { expect, test, type Page } from '@playwright/test';
import { chooseFile, makePng, openSample } from './helpers';

const view = (page: Page) => page.getByRole('group', { name: 'View' });

async function rectDesign(page: Page) {
  await page.goto('/#/new');
  await page.getByRole('button', { name: 'Create design' }).click();
  await page.getByRole('button', { name: 'Start with a blank canvas' }).click();
  await page.keyboard.press('u');
  const box = (await page.locator('.overlay-layer').boundingBox())!;
  const c = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  await page.mouse.move(c.x - 90, c.y - 70);
  await page.mouse.down();
  await page.mouse.move(c.x - 20, c.y - 30, { steps: 3 });
  await page.mouse.up();
  await expect(page.locator('.row', { hasText: 'Rectangle 1' })).toBeVisible();
  return c;
}

test.describe('canvas behaviour', () => {
  test('the empty-canvas card goes away for good once you import from it', async ({ page }) => {
    await page.goto('/#/new');
    await page.getByRole('button', { name: 'Create design' }).click();
    const card = page.getByText('Start with your artwork');
    await expect(card).toBeVisible();
    const png = makePng(40, 40, (x, y) => (x > 10 && x < 30 && y > 10 && y < 30 ? [200, 30, 40] : [255, 255, 255]));
    await chooseFile(page, () => page.getByRole('button', { name: 'Import artwork…' }).click(), { name: 'logo.png', mimeType: 'image/png', buffer: png });
    // Images open the tracer; even cancelling it leaves the card gone.
    await expect(page.getByRole('dialog', { name: 'Trace image' })).toBeVisible();
    await page.getByRole('dialog', { name: 'Trace image' }).getByRole('button', { name: 'Cancel' }).click();
    await expect(card).toHaveCount(0);
    await page.reload();
    await expect(page.locator('.canvas-wrap')).toBeVisible();
    await expect(card).toHaveCount(0);
  });

  test('picking any tool dismisses the empty-canvas card, even after going back to Select', async ({ page }) => {
    await page.goto('/#/new');
    await page.getByRole('button', { name: 'Create design' }).click();
    await expect(page.getByText('Start with your artwork')).toBeVisible();
    await page.keyboard.press('p');
    await page.keyboard.press('v');
    await expect(page.getByText('Start with your artwork')).toHaveCount(0);
  });

  test('the knife cuts a shape in two along the line you drag', async ({ page }) => {
    const c = await rectDesign(page);
    await page.getByRole('button', { name: 'Knife' }).click();
    // A line that stops inside the shape leaves it whole.
    await page.mouse.move(c.x - 55, c.y - 90);
    await page.mouse.down();
    await page.mouse.move(c.x - 55, c.y - 50, { steps: 3 });
    await page.mouse.up();
    await expect(page.getByText('Draw the line all the way across the shape to cut it.')).toBeVisible();
    await expect(page.locator('.row', { hasText: 'Rectangle 1' })).toHaveCount(1);
    // Across it: two pieces in its place, one undo step.
    await page.mouse.move(c.x - 55, c.y - 90);
    await page.mouse.down();
    await page.mouse.move(c.x - 55, c.y - 10, { steps: 3 });
    await page.mouse.up();
    await expect(page.locator('.row', { hasText: 'Rectangle 1 (1)' })).toBeVisible();
    await expect(page.locator('.row', { hasText: 'Rectangle 1 (2)' })).toBeVisible();
    await page.keyboard.press('Control+z');
    await expect(page.locator('.row', { hasText: 'Rectangle 1' })).toHaveCount(1);
  });

  test('designs always open in the Artwork view', async ({ page }) => {
    await openSample(page);
    await expect(view(page).getByRole('button', { name: 'Artwork' })).toHaveAttribute('aria-pressed', 'true');
    await page.reload();
    await expect(view(page).getByRole('button', { name: 'Artwork' })).toHaveAttribute('aria-pressed', 'true');
  });

  test('changing the stitch type changes how the object looks in Artwork', async ({ page }) => {
    await openSample(page);
    await page.locator('.row', { hasText: 'Badge fill' }).click();
    const art = page.locator('.overlay-layer [data-type]').first();
    await expect(art).toHaveAttribute('data-type', 'tatami');
    const before = await page.locator('.overlay-layer').innerHTML();
    await page.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Contour' }).click();
    await expect(page.locator('.overlay-layer [data-type="contour"]')).toHaveCount(1);
    await page.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Satin' }).click();
    await expect(page.locator('.overlay-layer [data-type="satin"]')).toHaveCount(2); // badge + border
    await page.getByRole('group', { name: 'Stitch type' }).getByRole('button', { name: 'Tatami' }).click();
    // Angle changes are visible immediately, too.
    const angle = page.getByLabel('Angle in degrees');
    await angle.fill('10');
    await angle.press('Enter');
    expect(await page.locator('.overlay-layer').innerHTML()).not.toBe(before);
    await expect(page.locator('.overlay-layer pattern[patternTransform="rotate(-10)"]')).toHaveCount(1);
  });

  test('dragging commits on release as a single undo step', async ({ page }) => {
    const c = await rectDesign(page);
    await expect(page.locator('.topbar[data-save-state="saved"]')).toHaveCount(1);
    const box = (await page.locator('.overlay-layer rect.selbox').boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 60, box.y + box.height / 2 + 30, { steps: 8 });
    // Mid-drag the box follows the pointer but the document is untouched (nothing to save).
    const mid = (await page.locator('.overlay-layer rect.selbox').boundingBox())!;
    expect(mid.x - box.x).toBeGreaterThan(50);
    await expect(page.locator('.topbar[data-save-state="saved"]')).toHaveCount(1);
    await page.mouse.up();
    const after = (await page.locator('.overlay-layer rect.selbox').boundingBox())!;
    expect(Math.round(after.x - box.x)).toBeGreaterThan(50);
    await page.keyboard.press('ControlOrMeta+z');
    await expect.poll(async () => Math.round((await page.locator('.overlay-layer rect.selbox').boundingBox())!.x)).toBe(Math.round(box.x));
    void c;
  });

  test('grid toggles and snap-to-grid lands on grid lines', async ({ page }) => {
    await rectDesign(page);
    const design = page.getByRole('region', { name: 'Design' });
    const gridSwitch = design.getByRole('switch', { name: 'Show grid' });
    await expect(gridSwitch).toHaveAttribute('aria-checked', 'true');
    await page.keyboard.press('g');
    await expect(gridSwitch).toHaveAttribute('aria-checked', 'false');
    await page.keyboard.press('g');
    await design.getByLabel('Grid size').selectOption('100'); // 10 mm
    await design.getByRole('button', { name: 'Objects & hoop' }).click(); // smart snap off: pure grid
    await design.getByRole('button', { name: 'Grid', exact: true }).click(); // snap to grid on
    const box = (await page.locator('.overlay-layer rect.selbox').boundingBox())!;
    await page.mouse.move(box.x + 10, box.y + 10);
    await page.mouse.down();
    await page.mouse.move(box.x + 47, box.y + 23, { steps: 5 });
    await page.mouse.up();
    // The shape's top-left corner sits on a 10 mm grid line: check via the Selection panel geometry.
    const pos = await page.evaluate(() => {
      // Read the store through the dims label anchor: the selbox is 4 px outside the bounds.
      const r = document.querySelector('.overlay-layer rect.selbox')!.getBoundingClientRect();
      const svg = document.querySelector('.overlay-layer')!.getBoundingClientRect();
      return { x: r.left - svg.left + 4, y: r.top - svg.top + 4, w: svg.width, h: svg.height };
    });
    const zoom = Number((await page.locator('.zoom-val').innerText()).replace('%', '')) / 100; // px per mm
    const mmX = (pos.x - pos.w / 2) / zoom;
    const mmY = (pos.y - pos.h / 2) / zoom;
    expect(Math.abs(mmX - Math.round(mmX / 10) * 10)).toBeLessThan(0.6);
    expect(Math.abs(mmY - Math.round(mmY / 10) * 10)).toBeLessThan(0.6);
    // Restore defaults for other tests in this browser profile.
    await design.getByRole('button', { name: 'Grid', exact: true }).click();
    await design.getByRole('button', { name: 'Objects & hoop' }).click();
  });

  test('smart snap aligns to the hoop center and shows a guide', async ({ page }) => {
    await rectDesign(page);
    const svg = (await page.locator('.overlay-layer').boundingBox())!;
    const box = (await page.locator('.overlay-layer rect.selbox').boundingBox())!;
    const cx = box.x + box.width / 2;
    // Drag so the shape's center lands ~2 px right of the hoop's vertical center line.
    const targetX = svg.x + svg.width / 2 + 2;
    await page.mouse.move(cx, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(targetX, box.y + box.height / 2 + 1, { steps: 6 });
    await expect(page.locator('.snap-guides line')).toHaveCount(1);
    await page.mouse.up();
    await expect(page.locator('.snap-guides')).toHaveCount(0);
    const after = (await page.locator('.overlay-layer rect.selbox').boundingBox())!;
    expect(Math.abs(after.x + after.width / 2 - (svg.x + svg.width / 2))).toBeLessThan(1.5);
  });

  test('the rotate handle turns the selection freely, in 15° steps with Shift', async ({ page }) => {
    await rectDesign(page);
    await page.keyboard.press('v');
    await page.locator('.seq-list .row', { hasText: 'Rectangle 1' }).click();
    const width = page.getByLabel('Width in mm');
    const height = page.getByLabel('Height in mm');
    const w0 = parseFloat(await width.inputValue());
    const h0 = parseFloat(await height.inputValue());
    const knob = page.locator('[data-handle="rotate"]');
    await expect(knob).toBeVisible();
    const kb = (await knob.boundingBox())!;
    const sb = (await page.locator('.selbox').boundingBox())!;
    const center = { x: sb.x + sb.width / 2, y: sb.y + sb.height / 2 };
    // Drag the knob from above the center round to the right of it: a quarter turn clockwise.
    await page.mouse.move(kb.x + kb.width / 2, kb.y + kb.height / 2);
    await page.mouse.down();
    await page.keyboard.down('Shift');
    await page.mouse.move(center.x + 60, center.y - 25, { steps: 4 });
    await page.mouse.move(center.x + 80, center.y + 2, { steps: 4 });
    await expect(page.locator('.sel-dims')).toContainText('-90°');
    await page.mouse.up();
    await page.keyboard.up('Shift');
    // A quarter turn swaps width and height.
    await expect.poll(async () => parseFloat(await width.inputValue())).toBeCloseTo(h0, 0);
    await expect.poll(async () => parseFloat(await height.inputValue())).toBeCloseTo(w0, 0);
    // One undo step puts it back.
    await page.keyboard.press('ControlOrMeta+z');
    await expect.poll(async () => parseFloat(await width.inputValue())).toBeCloseTo(w0, 0);
  });

  test('size and position boxes set exact width, height and place', async ({ page }) => {
    await rectDesign(page);
    await page.keyboard.press('v');
    await page.locator('.seq-list .row', { hasText: 'Rectangle 1' }).click();
    const width = page.getByLabel('Width in mm');
    const height = page.getByLabel('Height in mm');
    const h0 = parseFloat(await height.inputValue());
    const w0 = parseFloat(await width.inputValue());
    // Proportions kept by default.
    await width.fill(String(w0 * 2));
    await width.press('Enter');
    await expect.poll(async () => parseFloat(await height.inputValue())).toBeCloseTo(h0 * 2, 0);
    // Unlocked: only the height changes.
    await page.getByRole('button', { name: 'Keep proportions' }).click();
    await height.fill('30');
    await height.press('Enter');
    await expect(height).toHaveValue('30.0');
    await expect.poll(async () => parseFloat(await width.inputValue())).toBeCloseTo(w0 * 2, 0);
    // Center it on the hoop.
    const x = page.getByLabel(/Horizontal position in mm/);
    const y = page.getByLabel(/Vertical position in mm/);
    await x.fill('0');
    await x.press('Enter');
    await y.fill('0');
    await y.press('Enter');
    await expect(x).toHaveValue('0.0');
    await expect(y).toHaveValue('0.0');
    // Turn buttons use the step box.
    await page.getByLabel('Turn step in degrees').fill('90');
    await page.getByLabel('Turn step in degrees').press('Enter');
    await page.getByRole('button', { name: 'Turn right 90°' }).click();
    await expect.poll(async () => parseFloat(await width.inputValue())).toBeCloseTo(30, 0);
  });
});
