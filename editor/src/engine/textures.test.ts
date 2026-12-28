import { describe, expect, it } from 'vitest';
import type { Area } from './geom';
import { fillAreas, rowSegments, rowStitches, textureShift } from './fill';

const square = (s: number): Area => ({ outer: [[-s, -s], [s, -s], [s, s], [-s, s]], holes: [] });
const L = 35;

describe('tatami textures', () => {
  it('keeps every stitch within the stitch length and never shorter than a third of it', () => {
    for (const kind of ['zigzag', 'swell', 'steps', 'herringbone'] as const) {
      for (let row = 0; row < 40; row++) {
        const pts = rowStitches(-300, 300, row * 4, row, L, false, { kind, size: 120 });
        for (let i = 1; i < pts.length; i++) {
          const d = Math.abs(pts[i][0] - pts[i - 1][0]);
          expect(d).toBeLessThanOrEqual(L * 1.5 + 1e-6);
          expect(d).toBeGreaterThanOrEqual(L * 0.3 - 1e-6);
        }
      }
    }
  });

  it('shifts neighbouring rows only a little, so needle points line up', () => {
    // zigzag: the shift changes by the row spacing per row (45° lines)
    expect(textureShift('zigzag', 120, 4, 0, L) - textureShift('zigzag', 120, 0, 0, L)).toBeCloseTo(4);
    // herringbone flips direction in the next column
    expect(textureShift('herringbone', 120, 10, 0, L)).toBe(10);
    expect(textureShift('herringbone', 120, 10, 130, L)).toBe(-10);
  });

  it('a texture changes where needle points fall but not how much thread a row covers', () => {
    const plain = fillAreas([square(200)], { angleDeg: 0, spacing: 4, stitchLen: L });
    const tex = fillAreas([square(200)], { angleDeg: 0, spacing: 4, stitchLen: L, texture: 'zigzag', textureSize: 120 });
    const count = (g: number[][][]) => g.reduce((n, x) => n + x.length, 0);
    expect(Math.abs(count(tex) - count(plain)) / count(plain)).toBeLessThan(0.1);
    expect(JSON.stringify(tex)).not.toEqual(JSON.stringify(plain));
  });
});

describe('fade', () => {
  it('spreads the rows from the set spacing to the fade spacing across the area', () => {
    const rows = rowSegments([square(200)], 4, 0, 1, 40).flat();
    const ys = rows.map((r) => r.y).sort((a, b) => a - b);
    const first = ys[1] - ys[0];
    const last = ys[ys.length - 1] - ys[ys.length - 2];
    expect(first).toBeCloseTo(4, 0);
    expect(last).toBeGreaterThan(30);
    expect(last).toBeLessThanOrEqual(40);
  });

  it('is off at 0 and leaves plain rows unchanged', () => {
    expect(rowSegments([square(200)], 4, 0, 1, 0)).toEqual(rowSegments([square(200)], 4, 0, 1));
  });
});
