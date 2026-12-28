import { describe, expect, it } from 'vitest';
import { appliqueCutDxf, appliqueCutPlt, appliqueCutSvg } from '../export/cutFile';
import { laydownObject } from '../model/laydown';
import sample from '../model/harbor-club-badge.tatami.json';
import { CMD, type Project, type StitchObject } from '../model/types';
import { generateObject, openSpans } from './objects';
import { generatePlan } from './plan';

const square = (id: string, x: number, y: number, s: number, type: StitchObject['type'] = 'applique', params: StitchObject['params'] = {}): StitchObject => ({
  id,
  name: id,
  type,
  thread: 't1',
  visible: true,
  locked: false,
  geometry: { kind: 'polygon', points: [[x, y], [x + s, y], [x + s, y + s], [x, y + s]] },
  params,
  advanced: {},
});
const stops = (o: StitchObject) => generateObject(o, 'cotton', null).filter((p) => 'stop' in p).length;
const project = (objects: StitchObject[]): Project => ({ ...(JSON.parse(JSON.stringify(sample)) as Project), objects });

describe('appliqué', () => {
  it('stops as chosen', () => {
    expect(stops(square('a', 0, 0, 300))).toBe(2);
    expect(stops(square('a', 0, 0, 300, 'applique', { applStops: 'precut' }))).toBe(1);
    expect(stops(square('a', 0, 0, 300, 'applique', { applStops: 'trim' }))).toBe(1);
    expect(stops(square('a', 0, 0, 300, 'applique', { applStops: 'none' }))).toBe(0);
  });

  it('leaves the edge under a later shape uncovered (partial appliqué)', () => {
    const ring: [number, number][] = [[0, 0], [300, 0], [300, 300], [0, 300]];
    // A shape over the right side.
    const over = [{ outer: [[250, -50], [400, -50], [400, 350], [250, 350]] as [number, number][], holes: [] }];
    const spans = openSpans(ring, over);
    expect(spans).toHaveLength(1);
    expect(spans[0].closed).toBe(false);
    expect(Math.max(...spans[0].pts.map((p) => p[0]))).toBeLessThan(260);
    expect(openSpans(ring, [])).toEqual([{ pts: ring, closed: true }]);
    // In a plan: fewer cover stitches when the later shape is there.
    const base = square('a', 0, 0, 300, 'applique', { partialCover: true });
    const alone = generatePlan(project([base])).stitchCount;
    const covered = generatePlan(project([base, square('b', 250, -50, 150, 'tatami')])).objectStats[0];
    expect(covered.stitches).toBeLessThan(alone);
  });

  it('writes cut files in SVG, DXF and PLT', () => {
    const objs = [square('a', 0, 0, 300)];
    expect(appliqueCutSvg(objs)).toContain('<svg');
    const dxf = appliqueCutDxf(objs)!;
    expect(dxf).toContain('POLYLINE');
    expect(dxf.trim().endsWith('EOF')).toBe(true);
    const plt = appliqueCutPlt(objs)!;
    // 30 mm square plus a 2 mm margin: corners at 80 and 1280 units (40 per mm).
    expect(plt).toContain('PU80,1280');
    expect(plt).toContain('1280,80');
    // Mirrored SVG flips left-right.
    expect(appliqueCutSvg(objs, true)).not.toEqual(appliqueCutSvg(objs));
  });
});

describe('machine stop without a colour change', () => {
  it('stops before an object of the same colour', () => {
    const a = square('a', 0, 0, 200, 'tatami');
    const b = { ...square('b', 400, 0, 200, 'tatami'), advanced: { stopBefore: true } };
    const plan = generatePlan(project([a, b]));
    expect(Array.from(plan.cmds).filter((c) => c === CMD.STOP)).toHaveLength(1);
    expect(plan.colorBlocks).toHaveLength(1);
    expect(Array.from(generatePlan(project([a, { ...b, advanced: {} }])).cmds).filter((c) => c === CMD.STOP)).toHaveLength(0);
  });
});

describe('laydown', () => {
  it('covers the whole design with an open mesh, bridging small gaps', () => {
    const lay = laydownObject([square('a', 0, 0, 200, 'tatami'), square('b', 240, 0, 200, 'tatami')], 't1', 'l')!;
    expect(lay.name).toBe('Laydown');
    expect(lay.geometry.kind).toBe('compound');
    // The 4 mm gap between the two squares is bridged: one piece.
    expect(lay.geometry.kind === 'compound' && lay.geometry.parts.length).toBe(1);
    const plan = generatePlan(project([lay]));
    expect(plan.stitchCount).toBeGreaterThan(50);
    // Far lighter than a normal fill of the same shape.
    const full = generatePlan(project([{ ...lay, params: {} }]));
    expect(plan.stitchCount).toBeLessThan(full.stitchCount / 2);
  });

  it('works under an opened stitch file', () => {
    const data: number[] = [];
    for (let i = 0; i <= 40; i++) data.push(i * 10, (i % 2) * 100, CMD.STITCH);
    const raw: StitchObject = { ...square('r', 0, 0, 10, 'stitches'), geometry: { kind: 'stitches', data } };
    expect(laydownObject([raw], 't1', 'l')).not.toBeNull();
  });
});
