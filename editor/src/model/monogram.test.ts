import { describe, expect, it } from 'vitest';
import { generateObject } from '../engine/objects';
import { boxCorners, monogramBorder, monogramOrnaments, MONOGRAM_BORDERS, MONOGRAM_ORNAMENTS, type Box } from './monogram';
import type { Pt } from './types';

const letters: Box = { minX: -300, minY: -125, maxX: 300, maxY: 125 };

function inside(p: Pt, poly: Pt[]): boolean {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}

const stitchCount = (o: Parameters<typeof generateObject>[0]) =>
  generateObject(o, 'cotton', null).reduce((n, p) => n + ('pts' in p ? p.pts.length : 0), 0);

describe('monogram ornaments', () => {
  for (const { value } of MONOGRAM_ORNAMENTS.filter((o) => o.value !== 'none')) {
    it(`${value}: sews, stays clear of the letters' middle, and is the same on both sides`, () => {
      const { objects, points } = monogramOrnaments(value, letters, 250, 't', 'g');
      expect(objects.length).toBeGreaterThan(0);
      for (const o of objects) {
        expect(o.group).toBe('g');
        expect(stitchCount(o)).toBeGreaterThan(20);
      }
      // Left and right are mirror images.
      const xs = points.map((p) => p[0]);
      expect(Math.min(...xs)).toBeCloseTo(-Math.max(...xs), -1);
      // Nothing over the middle letter.
      expect(points.some((p) => Math.abs(p[0]) < 100 && Math.abs(p[1]) < 100)).toBe(false);
    });
  }
  it('none adds nothing', () => {
    expect(monogramOrnaments('none', letters, 250, 't', 'g').objects).toEqual([]);
  });
});

describe('monogram borders', () => {
  for (const { value } of MONOGRAM_BORDERS.filter((o) => o.value !== 'none')) {
    it(`${value}: a satin ring whose inside edge clears the letters and ornaments`, () => {
      const orn = monogramOrnaments('laurel', letters, 250, 't', 'g');
      const pts = [...boxCorners(letters), ...orn.points];
      const b = monogramBorder(value, pts, 250, 't', 'g')!;
      expect(b.type).toBe('satin');
      if (b.geometry.kind !== 'satin' || b.geometry.railA.kind !== 'polyline' || b.geometry.railB.kind !== 'polyline') throw new Error('not a satin column');
      const a = b.geometry.railA.points;
      const c = b.geometry.railB.points;
      expect(a.length).toBe(c.length);
      // Closed: each rail ends where it starts.
      expect(a[0]).toEqual(a[a.length - 1]);
      // The inner rail is the one with the smaller area; every content point is inside it.
      const area = (poly: Pt[]) => Math.abs(poly.reduce((s, p, i) => s + p[0] * poly[(i + 1) % poly.length][1] - poly[(i + 1) % poly.length][0] * p[1], 0) / 2);
      const inner = area(a) < area(c) ? a : c;
      expect(pts.every((p) => inside(p, inner))).toBe(true);
      expect(stitchCount(b)).toBeGreaterThan(200);
    });
  }
  it('none adds nothing', () => {
    expect(monogramBorder('none', boxCorners(letters), 250, 't', 'g')).toBeNull();
  });
});
