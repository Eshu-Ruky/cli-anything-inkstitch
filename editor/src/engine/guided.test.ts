import { describe, expect, it } from 'vitest';
import { fillAreas, guideAngle } from './fill';
import { areasOf, type P } from './geom';

const square = areasOf({ kind: 'polygon', points: [[-300, -300], [300, -300], [300, 300], [-300, 300]] });

/** Direction (degrees, 0..180) of the long stitches near x. */
function stitchDirs(groups: P[][], near: (p: P) => boolean): number[] {
  const out: number[] = [];
  for (const g of groups) {
    for (let i = 1; i < g.length; i++) {
      const [a, b] = [g[i - 1], g[i]];
      const d = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (d < 20 || !near(a)) continue;
      out.push(((Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI + 360) % 180);
    }
  }
  return out;
}
const median = (v: number[]) => v.slice().sort((a, b) => a - b)[Math.floor(v.length / 2)];

describe('curved fill along a guide line', () => {
  it('a straight guide gives rows along it', () => {
    const guide: P[] = [[-200, 200], [200, -200]]; // up and to the right on screen
    expect(guideAngle(guide)).toBeCloseTo(45);
    const dirs = stitchDirs(fillAreas(square, { angleDeg: 0, spacing: 4, stitchLen: 30, guide }), () => true);
    // Screen direction of (1, -1) is 135° in y-down atan2 terms.
    expect(median(dirs)).toBeCloseTo(135, -1);
  });

  it('rows bend with a curved guide and still cover the shape', () => {
    // A rainbow arch: rising on the left, falling on the right.
    const guide: P[] = [];
    for (let x = -300; x <= 300; x += 30) guide.push([x, -((300 * 300 - x * x) / 600)]);
    const groups = fillAreas(square, { angleDeg: 0, spacing: 4, stitchLen: 30, guide });
    const left = median(stitchDirs(groups, (p) => p[0] < -200));
    const right = median(stitchDirs(groups, (p) => p[0] > 200));
    expect(left).toBeGreaterThan(100); // climbing (up-right on screen)
    expect(left).toBeLessThan(170);
    expect(right).toBeGreaterThan(10); // falling (down-right on screen)
    expect(right).toBeLessThan(80);
    // Every stitch stays inside the square (small pull-comp tolerance).
    for (const g of groups) for (const [x, y] of g) expect(Math.max(Math.abs(x), Math.abs(y))).toBeLessThan(305);
    // Roughly as many stitches as a straight fill of the same square.
    const plain = fillAreas(square, { angleDeg: 0, spacing: 4, stitchLen: 30 }).flat().length;
    const curved = groups.flat().length;
    expect(curved / plain).toBeGreaterThan(0.8);
    expect(curved / plain).toBeLessThan(1.6);
  });
});

describe('reverse fade', () => {
  it('puts the dense rows at the other side', () => {
    const rowsY = (rev: boolean) => {
      const ys = new Set<number>();
      for (const g of fillAreas(square, { angleDeg: 0, spacing: 4, stitchLen: 30, fadeTo: 40, fadeReverse: rev })) for (const p of g) ys.add(Math.round(p[1]));
      return [...ys].sort((a, b) => a - b);
    };
    const count = (ys: number[], top: boolean) => ys.filter((y) => (top ? y < 0 : y > 0)).length;
    const fwd = rowsY(false);
    const rev = rowsY(true);
    expect(Math.sign(count(fwd, true) - count(fwd, false))).toBe(-Math.sign(count(rev, true) - count(rev, false)));
  });
});
