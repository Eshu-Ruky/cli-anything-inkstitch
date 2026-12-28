import { describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import { checkWarnings } from '../engine/warnings';
import { createProject } from '../model/project';
import { CMD } from '../model/types';
import { autoDigitize, type RasterImage, type RGB } from './autoDigitize';
import { borderPart, demand, pickShades, sfumatoPhoto, shareSolver, shrink, wander } from './sfumato';

const picture = (w: number, h: number, at: (x: number, y: number) => number[]): RasterImage => {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const [r, g, b, a = 255] = at(x, y);
      data.set([r, g, b, a], (y * w + x) * 4);
    }
  return { width: w, height: h, data };
};
const WHITE: RGB = [255, 255, 255];

/** Share of the square's middle covered by 0.37 mm thread along the lines (mm), 0.1 mm samples. */
function covered(lines: number[][][], size: number): number {
  const n = Math.round(size * 10);
  const hit = new Uint8Array(n * n);
  for (const l of lines)
    for (let i = 1; i < l.length; i++) {
      const [a, b] = [l[i - 1], l[i]];
      const steps = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 0.05);
      for (let k = 0; k <= steps; k++) {
        const [cx, cy] = [a[0] + ((b[0] - a[0]) * k) / steps, a[1] + ((b[1] - a[1]) * k) / steps];
        for (let y = Math.ceil((cy - 0.185) * 10); y <= (cy + 0.185) * 10; y++)
          for (let x = Math.ceil((cx - 0.185) * 10); x <= (cx + 0.185) * 10; x++)
            if (x >= 0 && y >= 0 && x < n && y < n && Math.hypot(x / 10 - cx, y / 10 - cy) <= 0.185) hit[y * n + x] = 1;
      }
    }
  let sum = 0;
  let all = 0;
  for (let y = 40; y < n - 40; y++) for (let x = 40; x < n - 40; x++) (sum += hit[y * n + x]), all++;
  return sum / all;
}

describe('sfumato', () => {
  it.each([0.25, 0.5, 0.75])('covers a flat tone as much as asked (%d)', (share) => {
    const cells = 100; // 40 mm
    const lines = wander(new Float64Array(cells * cells).fill(demand(share, 0)), cells, cells, 0);
    expect(Math.abs(covered(lines, 40) - share)).toBeLessThan(0.08);
  });

  it('mixes threads and fabric to the colour of the picture', () => {
    // The same mixes as the command line tool's thread_shares, to three decimals.
    const same = (c: RGB, threads: RGB[], want: number[]) => shareSolver(WHITE, threads)(c).forEach((v, i) => expect(v).toBeCloseTo(want[i], 2));
    same([188, 188, 188], [[0, 0, 0]], [0.413]);
    same([200, 30, 30], [[200, 30, 30], [0, 0, 0]], [0.92, 0]);
    same([120, 90, 70], [[230, 200, 170], [140, 80, 50], [20, 20, 20]], [0, 0.911, 0.009]);
    expect(shareSolver(WHITE, [[0, 0, 0]])(WHITE)[0]).toBeLessThan(0.05);
  });

  it('picks the main colours, none nearly the same as another or as the fabric', () => {
    const img = picture(120, 60, (x) => (x < 30 ? [20, 20, 20] : x < 60 ? [24, 22, 21] : x < 90 ? [190, 40, 40] : [255, 255, 255]));
    const shades = pickShades(shrink(img, 60, 30, WHITE), WHITE, 6);
    expect(shades.some((c) => Math.max(...c) < 40)).toBe(true);
    expect(shades.some((c) => c[0] > 150 && c[1] < 70)).toBe(true);
    expect(shades.filter((c) => Math.max(...c) < 40)).toHaveLength(1);
    expect(shades.some((c) => Math.min(...c) > 245)).toBe(false);
  });

  it('sews the light threads first, in short stitches, tied and trimmed, the same each time', () => {
    const img = picture(100, 100, (x) => [255 - x * 2, 240 - x * 2, 230 - x * 2]);
    const o = { size: 500, colors: 4, density: 1, fabric: WHITE, threads: [] };
    const res = sfumatoPhoto(img, o);
    expect(res.objects.length).toBeGreaterThan(1);
    const again = sfumatoPhoto(img, o);
    expect(again.objects.map((x) => x.geometry)).toEqual(res.objects.map((x) => x.geometry));
    const lightness = res.objects.map((x) => parseInt(res.threads.find((t) => t.id === x.thread)!.hex.slice(3, 5), 16));
    expect(lightness).toEqual([...lightness].sort((a, b) => b - a));
    const p = { ...createProject({ machine: 'other', hoop: { id: 'h', width: 1000, height: 1000 }, fabric: 'cotton' }), objects: res.objects, threads: res.threads };
    const plan = generatePlan(p);
    for (let i = 1; i < plan.cmds.length; i++) if (plan.cmds[i] === CMD.STITCH) expect(Math.hypot(plan.xs[i] - plan.xs[i - 1], plan.ys[i] - plan.ys[i - 1])).toBeLessThanOrEqual(28);
    expect(checkWarnings(p, plan)).toEqual([]);
  });

  it('lays more thread at a higher amount', () => {
    const img = picture(80, 80, () => [120, 120, 120]);
    const count = (density: number) => sfumatoPhoto(img, { size: 400, colors: 1, density, fabric: WHITE, threads: [] }).objects.reduce((n, x) => n + (x.geometry.kind === 'stitches' ? x.geometry.data.length : 0), 0);
    expect(count(1.4)).toBeGreaterThan(count(1) * 1.2);
  });

  it('leaves transparent parts and the background bare', () => {
    const onlyRight = (img: RasterImage) => {
      const r = autoDigitize(img, { mode: 'photo', photoStyle: 'sfumato', colors: 3, removeBackground: true, fabricColor: '#FFFFFF', size: 400, threads: [] });
      expect(r.objects.length).toBeGreaterThan(0);
      for (const o of r.objects) if (o.geometry.kind === 'stitches') for (let i = 0; i < o.geometry.data.length; i += 3) expect(o.geometry.data[i]).toBeGreaterThan(-15);
    };
    onlyRight(picture(80, 80, (x) => (x < 40 ? [0, 0, 0, 0] : [30, 30, 30])));
    // A green background is left out; the same green inside the figure would be sewn.
    onlyRight(picture(80, 80, (x, y) => (x >= 40 && y > 4 && y < 75 && x < 76 ? [30, 30, 30] : [40, 160, 60])));
  });

  it('takes only the background that joins the border', () => {
    const labels = Int16Array.from([0, 0, 0, 0, 0, 0, 1, 1, 1, 0, 0, 1, 0, 1, 0, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0]);
    const out = borderPart(labels, 5, 5, 0);
    expect(out[0]).toBe(1);
    expect(out[12]).toBe(0);
  });
});
