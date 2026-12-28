import { describe, expect, it } from 'vitest';
import { CMD, type StitchPlan } from '../model/types';
import { underneathStitches } from './underneath';

function plan(pts: [number, number][]): StitchPlan {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const cmds = pts.map((_, i) => (i === 0 ? CMD.JUMP : CMD.STITCH));
  return {
    xs, ys, cmds, obj: pts.map(() => 0), colorBlocks: ['t'], objectStats: [], stitchCount: pts.length,
    bounds: { minX: Math.min(...xs), minY: Math.min(...ys), maxX: Math.max(...xs), maxY: Math.max(...ys) },
  } as unknown as StitchPlan;
}

describe('stitches underneath', () => {
  it('hides underlay that the top rows cross, keeps the top rows', () => {
    const pts: [number, number][] = [];
    // Underlay: three runs across (0°), 3 mm apart.
    for (const y of [20, 50, 80]) pts.push([0, y], [100, y]);
    // Top fill: rows down the page (90°) every 0.4 mm, 3.5 mm stitches.
    for (let x = 0; x <= 100; x += 4) {
      const down = (x / 4) % 2 === 0;
      for (let k = 0; k <= 100; k += 35) pts.push([x, down ? Math.min(k, 100) : 100 - Math.min(k, 100)]);
      pts.push([x, down ? 100 : 0]);
    }
    const p = plan(pts);
    const under = underneathStitches(p);
    // Underlay stitches (indexes 1..5 cover the three runs and the moves between them).
    expect(under[1]).toBe(1);
    expect(under[3]).toBe(1);
    expect(under[5]).toBe(1);
    // Nothing of the top layer is hidden.
    const top = Array.from(under.slice(7));
    expect(top.filter((v) => v).length).toBe(0);
  });

  it('keeps a run that nothing sews across', () => {
    const p = plan([[0, 0], [50, 0], [100, 0], [100, 50]]);
    expect(Array.from(underneathStitches(p)).every((v) => v === 0)).toBe(true);
  });
});

describe('short stitches', () => {
  it('hides the short turns between hidden underlay rows', () => {
    const pts: [number, number][] = [[0, 20], [100, 20], [100, 25], [0, 25]];
    for (let x = 0; x <= 100; x += 4) {
      const down = (x / 4) % 2 === 0;
      pts.push([x, down ? 0 : 100], [x, down ? 35 : 65], [x, down ? 70 : 30], [x, down ? 100 : 0]);
    }
    const under = underneathStitches(plan(pts));
    expect(Array.from(under.slice(1, 4))).toEqual([1, 1, 1]);
  });
});

describe('travel along the rows', () => {
  it('hides a running-stitch travel that the rows sew over, keeps the rows', () => {
    // Travel: 2 mm running stitches along y = 50, then rows along x every 0.25 mm, 4 mm stitches.
    const pts: [number, number][] = [[0, 50]];
    for (let x = 20; x <= 100; x += 20) pts.push([x, 50]);
    const travelEnd = pts.length;
    for (let r = 0; r <= 40; r++) {
      const y = 25 + r * 2.5;
      const xsr = r % 2 === 0 ? [0, 40, 80, 100] : [100, 60, 20, 0];
      for (const x of xsr) pts.push([x, Math.round(y)]);
    }
    const under = underneathStitches(plan(pts));
    expect(Array.from(under.slice(1, travelEnd)).every((v) => v === 1)).toBe(true);
    // The last row has no rows after it: it shows.
    expect(Array.from(under.slice(-3)).every((v) => v === 0)).toBe(true);
  });
});
