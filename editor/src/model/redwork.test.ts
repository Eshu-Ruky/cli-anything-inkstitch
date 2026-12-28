import { describe, expect, it } from 'vitest';
import type { P } from '../engine/geom';
import { redworkRoutes } from './redwork';

const len = (pts: P[]) => pts.slice(1).reduce((s, p, i) => s + Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]), 0);

describe('redwork', () => {
  it('a cross of two lines becomes one run that sews every piece out and back', () => {
    const routes = redworkRoutes([
      [[0, 100], [200, 100]],
      [[100, 0], [100, 200]],
    ]);
    expect(routes).toHaveLength(1);
    expect(len(routes[0])).toBeCloseTo(800, 0); // 400 of lines, each sewn twice
    // Ends where it started (back along the lines).
    expect(routes[0][0]).toEqual(routes[0][routes[0].length - 1]);
  });

  it('a T joint and touching ends link up; a separate line is its own run', () => {
    const routes = redworkRoutes([
      [[0, 0], [300, 0]],
      [[150, 2], [150, 200]], // stops on the first line
      [[300, 0], [300, 200]], // starts at its end
      [[1000, 1000], [1100, 1000]], // apart
    ]);
    expect(routes).toHaveLength(2);
    expect(len(routes[0])).toBeCloseTo(2 * (300 + 198 + 200), -1);
    expect(len(routes[1])).toBeCloseTo(200, 0);
  });

  it('never jumps: every step of the route is along a drawn line', () => {
    const square: P[] = [[0, 0], [100, 0], [100, 100], [0, 100], [0, 0]];
    const diag: P[] = [[0, 0], [100, 100]];
    const [r] = redworkRoutes([square, diag]);
    for (let i = 1; i < r.length; i++) expect(Math.hypot(r[i][0] - r[i - 1][0], r[i][1] - r[i - 1][1])).toBeLessThanOrEqual(142);
    expect(len(r)).toBeCloseTo(2 * (400 + Math.SQRT2 * 100), 0);
  });
});
