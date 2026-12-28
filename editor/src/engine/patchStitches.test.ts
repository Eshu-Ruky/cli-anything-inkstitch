import { describe, expect, it } from 'vitest';
import { patchEdge } from '../model/arrange';
import type { StitchObject } from '../model/types';
import { dist, pointInArea, type P } from './geom';
import { generateObject } from './objects';
import { honeycomb } from './patterns';
import { ropeStitches } from './runStyles';

const obj = (type: StitchObject['type'], geometry: StitchObject['geometry'], params: StitchObject['params'] = {}): StitchObject => ({
  id: 'o', name: 'o', type, thread: 't', visible: true, locked: false, geometry, params, advanced: { underlay: 'none', pullComp: 0 },
});
const sewn = (o: StitchObject): P[][] => generateObject(o, 'cotton', null).flatMap((p) => ('pts' in p && p.pts ? [p.pts as P[]] : []));
const square: P[] = [[-200, -200], [200, -200], [200, 200], [-200, 200]];

describe('honeycomb fill', () => {
  it('draws regular hexagons: every wall is one side long', () => {
    const side = 50 / Math.sqrt(3);
    for (const line of honeycomb(0, 0, 300, 50, 0))
      for (let i = 1; i < line.length; i++) expect(dist(line[i - 1], line[i])).toBeCloseTo(side, 5);
  });

  it('each row ends its walls on the next row, so cells close', () => {
    const lines = honeycomb(0, 0, 200, 50, 0);
    const corner = (p: P) => `${p[0].toFixed(3)},${p[1].toFixed(3)}`;
    const next = new Set(lines[4].map(corner));
    const walls = lines[3].filter((_, i) => i % 4 === 2).filter((p) => Math.abs(p[0]) < 150);
    expect(walls.length).toBeGreaterThan(3);
    for (const p of walls) expect(next.has(corner(p))).toBe(true);
  });

  it('stays inside the shape and is far lighter than rows', () => {
    const hex = sewn(obj('tatami', { kind: 'polygon', points: square }, { fillPattern: 'hexagon' })).flat();
    const rows = sewn(obj('tatami', { kind: 'polygon', points: square })).flat();
    expect(hex.length).toBeGreaterThan(100);
    expect(hex.length).toBeLessThan(rows.length / 3);
    for (const p of hex) expect(pointInArea(p, { outer: [[-201, -201], [201, -201], [201, 201], [-201, 201]], holes: [] })).toBe(true);
  });
});

describe('rope runs', () => {
  it('winds the strands to both sides, the asked width across', () => {
    for (const n of [2, 3] as const) {
      const ys = ropeStitches([[0, 0], [1000, 0]], false, 25, 20, n, null).map((p) => p[1]);
      expect(Math.max(...ys)).toBeGreaterThan(8);
      expect(Math.max(...ys)).toBeLessThanOrEqual(10.01);
      expect(Math.min(...ys)).toBeLessThan(-8);
    }
  });

  it('sews all strands with one thread and no long jump between them', () => {
    for (const closed of [true, false]) {
      const pts = ropeStitches(square, closed, 25, 20, 3, null);
      for (let i = 1; i < pts.length; i++) expect(dist(pts[i - 1], pts[i])).toBeLessThan(30);
    }
  });

  it('two strands lie on opposite sides', () => {
    const pts = ropeStitches([[0, 0], [1000, 0]], false, 25, 20, 2, null);
    const half = pts.length / 2;
    const back = pts.slice(half).reverse();
    for (let i = 0; i < half; i++) expect(pts[i][1] + back[i][1]).toBeCloseTo(0, 5);
  });
});

describe('merrow patch edge', () => {
  const patch = (w = 30) => patchEdge([obj('tatami', { kind: 'polygon', points: square })], w, 't2');

  it('is a band around the shape, half on it and half past it', () => {
    const [edge, ...more] = patch();
    expect(more).toHaveLength(0);
    expect(edge.thread).toBe('t2');
    const pts = sewn({ ...edge, advanced: { underlay: 'none', pullComp: 0 } }).flat();
    const reach = Math.max(...pts.map((p) => Math.max(Math.abs(p[0]), Math.abs(p[1]))));
    expect(reach).toBeGreaterThan(213);
    expect(reach).toBeLessThan(217);
    const nearest = Math.min(...pts.map((p) => Math.max(Math.abs(p[0]), Math.abs(p[1]))));
    expect(nearest).toBeGreaterThan(170);
  });

  it('binds along the inside, whichever way round the rails are given', () => {
    const [edge] = patch();
    if (edge.geometry.kind !== 'satin') throw new Error('satin expected');
    const swapped = { ...edge, geometry: { ...edge.geometry, railA: edge.geometry.railB, railB: edge.geometry.railA } };
    for (const e of [edge, swapped]) {
      const pts = sewn({ ...e, advanced: { underlay: 'none', pullComp: 0 } }).flat();
      const out = (p: P) => Math.max(Math.abs(p[0]), Math.abs(p[1])) - 200;
      const flat = pts.filter((p) => Math.min(Math.abs(p[0]), Math.abs(p[1])) < 120);
      const inside = flat.filter((p) => out(p) < -3).length;
      const outside = flat.filter((p) => out(p) > 3).length;
      expect(inside / outside).toBeGreaterThan(1.7); // two inside needle points for each outside one
    }
  });

  it('leaves no hole at the corners: outside needle points stay close together', () => {
    const [edge] = patch(40);
    const pts = sewn({ ...edge, advanced: { underlay: 'none', pullComp: 0 } }).flat();
    // How far past the rounded square's own edge each needle point is.
    const past = (p: P) => Math.hypot(Math.max(Math.abs(p[0]) - 180, 0), Math.max(Math.abs(p[1]) - 180, 0)) - 20;
    const outside = pts.filter((p) => past(p) > 15);
    expect(outside.length).toBeGreaterThan(300);
    let gap = 0;
    for (let i = 1; i < outside.length; i++) gap = Math.max(gap, dist(outside[i - 1], outside[i]));
    expect(gap).toBeLessThan(12);
  });

  it('does not hammer one spot inside the corners', () => {
    const pts = sewn(patch(40)[0]).flat();
    const most = Math.max(...pts.map((p) => pts.filter((q) => dist(p, q) < 5).length));
    expect(most).toBeLessThan(9);
  });

  it('goes round separate shapes one by one and ignores holes', () => {
    const two = patchEdge([
      obj('tatami', { kind: 'circle', cx: -400, cy: 0, r: 150 }),
      obj('tatami', { kind: 'polygon', points: square, holes: [[[-50, -50], [50, -50], [50, 50], [-50, 50]]] }),
    ], 30, 't');
    expect(two).toHaveLength(2);
  });
});
