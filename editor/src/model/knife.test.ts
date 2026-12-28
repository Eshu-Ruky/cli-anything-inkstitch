import { describe, expect, it } from 'vitest';
import { areaOfAreas } from '../engine/clip';
import { areasOf, geometryBounds } from '../engine/geom';
import { cutPolyline, knifeObject, knifeTouches } from './knife';
import type { Geometry, StitchObject } from './types';

const obj = (geometry: Geometry, extra: Partial<StitchObject> = {}): StitchObject => ({
  id: 'o1',
  name: 'Fill 1',
  type: 'tatami',
  thread: 't1',
  visible: true,
  locked: false,
  geometry,
  params: { angleDeg: 30 },
  advanced: {},
  ...extra,
});
const square = (x0: number, y0: number, x1: number, y1: number): Geometry => ({ kind: 'polygon', points: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]] });
const area = (o: StitchObject) => areaOfAreas(areasOf(o.geometry));

describe('knife', () => {
  it('cuts a square in two along the line, keeping its settings and losing no area', () => {
    const o = obj(square(0, 0, 100, 100));
    const pieces = knifeObject(o, [50, -20], [50, 120])!;
    expect(pieces).toHaveLength(2);
    const [l, r] = pieces.map((p) => geometryBounds(p.geometry)!).sort((a, b) => a.minX - b.minX);
    expect(l).toEqual({ minX: 0, minY: 0, maxX: 50, maxY: 100 });
    expect(r).toEqual({ minX: 50, minY: 0, maxX: 100, maxY: 100 });
    expect(pieces.reduce((s, p) => s + area(p), 0)).toBeCloseTo(10000, -1);
    expect(pieces.every((p) => p.params.angleDeg === 30 && p.thread === 't1' && p.type === 'tatami')).toBe(true);
    expect(new Set(pieces.map((p) => p.id)).size).toBe(2);
    expect(pieces.map((p) => p.name)).toEqual(['Fill 1 (1)', 'Fill 1 (2)']);
  });

  it('cuts along a slanted line', () => {
    const pieces = knifeObject(obj(square(0, 0, 100, 100)), [-10, -10], [110, 110])!;
    expect(pieces).toHaveLength(2);
    pieces.forEach((p) => expect(area(p)).toBeCloseTo(5000, -2));
  });

  it('leaves a shape whole when the line stops inside it', () => {
    const o = obj(square(0, 0, 100, 100));
    expect(knifeTouches(o, [50, -20], [50, 60])).toBe(true);
    expect(knifeObject(o, [50, -20], [50, 60])).toBeNull();
  });

  it('misses a shape the line does not touch', () => {
    const o = obj(square(0, 0, 100, 100));
    expect(knifeTouches(o, [200, 0], [200, 100])).toBe(false);
    expect(knifeObject(o, [200, 0], [200, 100])).toBeNull();
  });

  it('cuts a ring into two C shapes', () => {
    const ring = obj({ kind: 'polygon', points: [[0, 0], [100, 0], [100, 100], [0, 100]], holes: [[[30, 30], [70, 30], [70, 70], [30, 70]]] });
    const pieces = knifeObject(ring, [50, -10], [50, 110])!;
    expect(pieces).toHaveLength(2);
    pieces.forEach((p) => expect(area(p)).toBeCloseTo(4200, -1));
  });

  it('groups pieces by side: a U cut across both arms gives the two tips and the base', () => {
    const u = obj({ kind: 'polygon', points: [[0, 0], [20, 0], [20, 80], [80, 80], [80, 0], [100, 0], [100, 100], [0, 100]] });
    const pieces = knifeObject(u, [-10, 40], [110, 40])!;
    expect(pieces).toHaveLength(2);
    const parts = pieces.map((p) => (p.geometry.kind === 'compound' ? p.geometry.parts.length : 0)).sort();
    expect(parts).toEqual([1, 2]);
  });

  it('turns cut lettering into plain shapes and drops kept stitches and sew points', () => {
    const o = obj(
      { kind: 'compound', parts: [{ points: [[0, 0], [40, 0], [40, 100], [0, 100]] }, { points: [[60, 0], [100, 0], [100, 100], [60, 100]] }] },
      { text: { content: 'II', font: 'geist', height: 100, spacing: 0, arc: 0, x: 50, y: 100 }, entry: [0, 0], kept: { data: [0, 0, 0], type: 'tatami', geometry: square(0, 0, 1, 1), params: {} } },
    );
    // Cut through the second letter only: the first letter goes with that letter's left half.
    const pieces = knifeObject(o, [80, -10], [80, 110])!;
    expect(pieces).toHaveLength(2);
    expect(pieces.every((p) => !p.text && !p.kept && !p.entry)).toBe(true);
    const areas = pieces.map(area).sort((a, b) => a - b);
    expect(areas[0]).toBeCloseTo(2000, -1);
    expect(areas[1]).toBeCloseTo(6000, -1);
  });

  it('cuts a run line where the knife crosses it', () => {
    expect(cutPolyline([[0, 0], [100, 0], [100, 100]], [50, -10], [50, 10])).toEqual([
      [[0, 0], [50, 0]],
      [[50, 0], [100, 0], [100, 100]],
    ]);
    const run = obj({ kind: 'polyline', points: [[0, 0], [100, 0]] }, { type: 'run' });
    expect(knifeObject(run, [30, -10], [30, 10])!.map((p) => p.geometry)).toEqual([
      { kind: 'polyline', points: [[0, 0], [30, 0]] },
      { kind: 'polyline', points: [[30, 0], [100, 0]] },
    ]);
  });

  it('cuts a satin column across both rails', () => {
    const satin = obj(
      { kind: 'satin', railA: { kind: 'polyline', points: [[0, 0], [100, 0]] }, railB: { kind: 'polyline', points: [[0, 30], [100, 30]] }, rungs: 'auto' },
      { type: 'satin' },
    );
    const pieces = knifeObject(satin, [40, -10], [40, 40])!;
    expect(pieces.map((p) => p.geometry)).toEqual([
      { kind: 'satin', railA: { kind: 'polyline', points: [[0, 0], [40, 0]] }, railB: { kind: 'polyline', points: [[0, 30], [40, 30]] }, rungs: 'auto' },
      { kind: 'satin', railA: { kind: 'polyline', points: [[40, 0], [100, 0]] }, railB: { kind: 'polyline', points: [[40, 30], [100, 30]] }, rungs: 'auto' },
    ]);
  });

  it('cuts a satin ring across into two curved columns', () => {
    const ring = obj({ kind: 'satin', railA: { kind: 'circle', cx: 0, cy: 0, r: 350 }, railB: { kind: 'circle', cx: 0, cy: 0, r: 412 }, rungs: 'auto' }, { type: 'satin' });
    expect(knifeTouches(ring, [-500, 0], [500, 0])).toBe(true);
    const pieces = knifeObject(ring, [-500, 0], [500, 0])!;
    expect(pieces).toHaveLength(2);
    for (const p of pieces) {
      const g = p.geometry;
      if (g.kind !== 'satin' || g.railA.kind !== 'polyline' || g.railB.kind !== 'polyline') throw new Error('not a column');
      const ys = [...g.railA.points, ...g.railB.points].map((q) => q[1]);
      // Each column stays on one side of the cut, and its rails start and end on it.
      expect(Math.min(...ys) >= 0 || Math.max(...ys) <= 0).toBe(true);
      for (const r of [g.railA.points, g.railB.points]) {
        expect(Math.abs(r[0][1])).toBeLessThanOrEqual(1);
        expect(Math.abs(r[r.length - 1][1])).toBeLessThanOrEqual(1);
      }
    }
    // Only into the hole: not across.
    expect(knifeObject(ring, [-500, 0], [0, 0])).toBeNull();
  });

  it('cuts a run around a circle into two open lines (no seam sewn across)', () => {
    const run = obj({ kind: 'circle', cx: 0, cy: 0, r: 310 }, { type: 'run' });
    const pieces = knifeObject(run, [0, -400], [0, 400])!;
    expect(pieces.map((p) => p.geometry.kind)).toEqual(['polyline', 'polyline']);
    for (const p of pieces) {
      const pts = (p.geometry as { points: [number, number][] }).points;
      expect(Math.abs(pts[0][0])).toBeLessThanOrEqual(1);
      expect(Math.abs(pts[pts.length - 1][0])).toBeLessThanOrEqual(1);
    }
    // Over the inside only, the line never crosses the outline.
    expect(knifeTouches(run, [-100, 0], [100, 0])).toBe(false);
  });

  it('does not cut locked objects or raw stitches', () => {
    expect(knifeObject(obj(square(0, 0, 100, 100), { locked: true }), [50, -20], [50, 120])).toBeNull();
    expect(knifeObject(obj({ kind: 'stitches', data: [0, 0, 0, 100, 0, 0] }), [50, -20], [50, 120])).toBeNull();
  });
});
