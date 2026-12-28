import { describe, expect, it } from 'vitest';
import { createProject } from '../model/project';
import { CMD, type ObjectParams, type Project, type Pt, type StitchType } from '../model/types';
import { travelRuns, underneathStitches } from '../render/underneath';
import { generatePlan } from './plan';

/** Closed curve through cubic pieces, 0.1 mm. */
function curve(start: Pt, ...parts: [Pt, Pt, Pt][]): Pt[] {
  const out: Pt[] = [];
  let a = start;
  for (const [b, c, d] of parts) {
    for (let i = 0; i < 40; i++) {
      const t = i / 40;
      const u = 1 - t;
      out.push([0, 1].map((k) => Math.round(u ** 3 * a[k] + 3 * u * u * t * b[k] + 3 * u * t * t * c[k] + t ** 3 * d[k])) as Pt);
    }
    a = d;
  }
  return out;
}

/** A tick with a fat heel on the left, a hollow above it and a long tail to the upper right. */
export const SWOOSH = curve([450, -180], [[150, -60], [-150, 60], [-270, 90]], [[-400, 120], [-430, 20], [-300, -140]], [[-560, 60], [-520, 260], [-300, 230]], [[-200, 215], [150, 20], [450, -180]]);
export const E_SHAPE: Pt[] = [[0, 0], [300, 0], [300, 60], [70, 60], [70, 120], [260, 120], [260, 180], [70, 180], [70, 240], [300, 240], [300, 300], [0, 300]];

export function sewn(type: StitchType, points: Pt[], params: ObjectParams = {}): Project {
  const p = createProject({ machine: 'brother', hoop: { id: '130x180', width: 1300, height: 1800 }, fabric: 'cotton-twill' });
  return { ...p, threads: [{ id: 't', name: 'Black', hex: '#111111', chartCode: null }], objects: [{ id: 'o', name: 'o', type, thread: 't', visible: true, locked: false, geometry: { kind: 'polygon', points }, params, advanced: { underlay: 'none' } }] };
}

/**
 * Longest unbroken line of travel (mm) that shows on the finished stitching: not covered by later
 * stitches, and across the rows beside it. Along the rows it lies between two of them and looks like one more.
 */
export function visibleTravelMm(p: Project): number {
  const plan = generatePlan(p);
  const { xs, ys, cmds } = plan;
  const run = travelRuns(xs, ys, cmds);
  const under = underneathStitches(plan);
  const rows: number[] = [];
  for (let i = 1; i < cmds.length; i++) if (!run[i] && cmds[i] === CMD.STITCH && Math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]) > 12) rows.push(i);
  const away = (i: number, x: number, y: number) => {
    const [dx, dy] = [xs[i] - xs[i - 1], ys[i] - ys[i - 1]];
    const t = Math.max(0, Math.min(1, ((x - xs[i - 1]) * dx + (y - ys[i - 1]) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(x - xs[i - 1] - t * dx, y - ys[i - 1] - t * dy);
  };
  let mm = 0;
  let longest = 0;
  for (let i = 1; i < cmds.length; i++) {
    if (!run[i] || under[i]) {
      mm = 0;
      continue;
    }
    const [dx, dy] = [xs[i] - xs[i - 1], ys[i] - ys[i - 1]];
    const [mx, my] = [(xs[i] + xs[i - 1]) / 2, (ys[i] + ys[i - 1]) / 2];
    const row = rows.reduce((a, b) => (away(b, mx, my) < away(a, mx, my) ? b : a));
    const [rx, ry] = [xs[row] - xs[row - 1], ys[row] - ys[row - 1]];
    const across = Math.abs(dx * ry - dy * rx) / (Math.hypot(dx, dy) * Math.hypot(rx, ry));
    if (across > Math.sin((25 * Math.PI) / 180)) mm += Math.hypot(dx, dy) / 10;
    longest = Math.max(longest, mm);
  }
  return longest;
}

describe('travel stays under the stitching', () => {
  it('the measure sees a line that is sewn on top', () => {
    const p = sewn('tatami', [[-200, -100], [200, -100], [200, 100], [-200, 100]], { angleDeg: 0 });
    const clean = visibleTravelMm(p);
    p.objects.push({ ...p.objects[0], id: 'l', type: 'run', geometry: { kind: 'polyline', points: [[-150, -80], [150, 80]] }, params: {} });
    expect(visibleTravelMm(p) - clean).toBeGreaterThan(30);
  });
  for (const [name, pts] of [['swoosh', SWOOSH], ['E', E_SHAPE]] as const) {
    for (let angle = 0; angle < 180; angle += 30) {
      it(`${name}, rows at ${angle}°`, () => expect(visibleTravelMm(sewn('tatami', pts, { angleDeg: angle }))).toBeLessThan(3));
    }
    it(`${name}, satin`, () => expect(visibleTravelMm(sewn('satin', pts))).toBeLessThan(3));
    it(`${name}, satin along its strokes`, () => expect(visibleTravelMm(sewn('satin', pts, { strokeSatin: true }))).toBeLessThan(3));
  }
  // Not by cutting the thread instead: the side parts are sewn first, on the way.
  // (At 60° the rows run along the hook's tip, which leaves a sliver on its own.)
  for (const angle of [0, 30, 90, 120, 150]) {
    it(`the swoosh is sewn without a cut, rows at ${angle}°`, () => expect(generatePlan(sewn('tatami', SWOOSH, { angleDeg: angle })).trims).toBe(0));
  }
});
