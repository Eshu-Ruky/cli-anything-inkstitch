import { describe, expect, it } from 'vitest';
import { generatePlan } from './plan';
import { generateObject } from './objects';
import { couchStitches } from './runStyles';
import { textureShift } from './fill';
import { buttonhole, eyelet } from '../screens/editor/drawTools';
import { globeObject } from '../model/envelope';
import { geometryBounds } from './geom';
import sample from '../model/harbor-club-badge.tatami.json';
import type { Project, StitchObject } from '../model/types';

const column = (style?: StitchObject['params']['satinStyle']): StitchObject => ({
  id: 's',
  name: 'Column',
  type: 'satin',
  thread: 't',
  visible: true,
  locked: false,
  geometry: { kind: 'satin', railA: { kind: 'polyline', points: [[0, 0], [600, 0]] }, railB: { kind: 'polyline', points: [[0, 40], [600, 40]] }, rungs: 'auto' },
  params: { satinStyle: style },
  advanced: { underlay: 'none' },
});
const top = (o: StitchObject) => {
  const ps = generateObject(o, 'cotton', null).filter((p) => 'pts' in p) as { pts: [number, number][] }[];
  return ps[ps.length - 1].pts;
};

describe('specialty stitches', () => {
  it('satin styles: open zigzag is sparse, fur has a ragged edge, S and swirl stay inside the column', () => {
    const plain = top(column());
    const zig = top(column('zigzag'));
    expect(zig.length).toBeLessThan(plain.length / 3);
    const fur = top(column('fur'));
    const edgeA = fur.filter((_, i) => i % 2 === 0).map((p) => p[1]);
    expect(Math.max(...edgeA) - Math.min(...edgeA)).toBeGreaterThan(8); // stops short by different amounts
    for (const st of ['s', 'swirl'] as const) {
      const pts = top(column(st));
      expect(pts.length).toBeGreaterThan(50);
      for (const [x, y] of pts) {
        expect(y).toBeGreaterThanOrEqual(-10);
        expect(y).toBeLessThanOrEqual(50);
        expect(x).toBeGreaterThanOrEqual(-10);
        expect(x).toBeLessThanOrEqual(610);
      }
    }
  });

  it('couching zigzags across the line, half the width each side', () => {
    const pts = couchStitches([[0, 0], [400, 0]], false, 30, 30, null);
    const ys = pts.map((p) => Math.round(p[1]));
    expect(Math.max(...ys)).toBe(15);
    expect(Math.min(...ys)).toBe(-15);
    expect(pts[pts.length - 1]).toEqual([400, 0]);
  });

  it('embossed textures shift needle points differently in neighbouring columns', () => {
    expect(textureShift('diamond', 100, 30, 10, 35)).toBe(-textureShift('diamond', 100, 30, 110, 35));
    expect(textureShift('basket', 100, 10, 10, 40)).not.toBe(textureShift('basket', 100, 10, 110, 40));
    expect(Number.isFinite(textureShift('scales', 100, 55, 37, 40))).toBe(true);
  });

  it('eyelets and buttonholes sew', () => {
    const p = structuredClone(sample) as Project;
    const e = eyelet(0, 0, 60, p.threads[0].id, 1);
    const b = buttonhole(-200, -40, 200, 40, p.threads[0].id, 2);
    const plan = generatePlan({ ...p, objects: [e, b] });
    expect(plan.objectStats.every((s) => s.stitches > 50)).toBe(true);
    expect(b.geometry.kind === 'compound' && b.geometry.parts).toHaveLength(4);
    // a box taller than wide gives an upright buttonhole
    const up = geometryBounds(buttonhole(-40, -200, 40, 200, 't', 3).geometry)!;
    expect(up.maxY - up.minY).toBeGreaterThan(up.maxX - up.minX);
  });

  it('3D globe keeps the outline and pushes inner points outward', () => {
    const o: StitchObject = { ...column(), type: 'tatami', geometry: { kind: 'polygon', points: [[-200, -200], [200, -200], [200, 200], [-200, 200]] }, params: {} };
    const g = globeObject(o, 100);
    const b = geometryBounds(g.geometry)!;
    expect(b.maxX).toBeLessThanOrEqual(285);
    const pts = g.geometry.kind === 'polygon' ? g.geometry.points : [];
    // a point halfway along the top edge (0,-200) moves outward from the middle
    const mid = pts.find((q) => Math.abs(q[0]) < 3)!;
    expect(mid[1]).toBeLessThan(-200);
  });
});

describe('satin controls', () => {
  it('auto spacing packs a narrow column closer and a wide one more openly', () => {
    const col = (w: number, auto: boolean): StitchObject => ({ ...column(), geometry: { kind: 'satin', railA: { kind: 'polyline', points: [[0, 0], [600, 0]] }, railB: { kind: 'polyline', points: [[0, w], [600, w]] }, rungs: 'auto' }, params: { autoSpacing: auto } });
    expect(top(col(15, true)).length).toBeGreaterThan(top(col(15, false)).length);
    expect(top(col(80, true)).length).toBeLessThan(top(col(80, false)).length);
  });

  it('a second underlay adds its own passes', () => {
    const o = { ...column(), geometry: { kind: 'satin' as const, railA: { kind: 'polyline' as const, points: [[0, 0], [600, 0]] as [number, number][] }, railB: { kind: 'polyline' as const, points: [[0, 60], [600, 60]] as [number, number][] }, rungs: 'auto' as const } };
    const count = (adv: StitchObject['advanced']) => generateObject({ ...o, advanced: adv }, 'cotton', null).filter((p) => 'underlay' in p && p.underlay).length;
    expect(count({ underlay: 'edge-run', underlay2: 'zigzag' })).toBe(count({ underlay: 'edge-run' }) + 1);
    const fill: StitchObject = { ...o, type: 'tatami', geometry: { kind: 'polygon', points: [[0, 0], [300, 0], [300, 300], [0, 300]] }, params: {} };
    const fills = (adv: StitchObject['advanced']) => generateObject({ ...fill, advanced: adv }, 'cotton', null).filter((p) => 'underlay' in p && p.underlay).length;
    expect(fills({ underlay: 'edge-run', underlay2: 'tatami' })).toBeGreaterThan(fills({ underlay: 'edge-run' }));
  });
});
