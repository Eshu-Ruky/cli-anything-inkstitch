import { describe, expect, it } from 'vitest';
import { generatePlan } from './plan';
import { generateObject, lapLegs } from './objects';
import { fillAreas } from './fill';
import { patternFill } from './patterns';
import { motifFor, motifFromLine } from './motifs';
import { deleteVertex, insertVertexAfter, listVertices, moveVertex, roundCorners, roundVertex } from '../model/nodes';
import { createProject } from '../model/project';
import { CMD, type Geometry, type StitchObject } from '../model/types';
import { HOOPS } from '../presets';

const sq = (x: number, y: number, s: number): [number, number][] => [[x, y], [x + s, y], [x + s, y + s], [x, y + s]];
const obj = (id: string, geometry: Geometry, extra: Partial<StitchObject> = {}): StitchObject => ({
  id,
  name: id,
  type: 'tatami',
  thread: 't1',
  visible: true,
  locked: false,
  geometry,
  params: {},
  advanced: { underlay: 'none' },
  ...extra,
});
const stitched = (o: StitchObject) => (generateObject(o, 'cotton', null).filter((p) => 'pts' in p) as { pts: [number, number][] }[]).flatMap((p) => p.pts);

describe('advanced part 4', () => {
  it('carving puts a needle point on the carved line in every row it crosses', () => {
    const area = { outer: sq(0, 0, 300), holes: [] };
    const carve: [number, number][] = [[150, -10], [150, 310]];
    const rows = fillAreas([area], { angleDeg: 0, spacing: 4, stitchLen: 40, carve: [carve] }).flat();
    const plain = fillAreas([area], { angleDeg: 0, spacing: 4, stitchLen: 40 }).flat();
    const onLine = (pts: [number, number][]) => pts.filter((p) => Math.abs(p[0] - 150) < 0.6).length;
    expect(onLine(rows)).toBeGreaterThan(60);
    expect(onLine(rows)).toBeGreaterThan(onLine(plain) * 2);
  });

  it('carving follows the drawn line only, not a line back from its end to its start', () => {
    const area = { outer: sq(0, 0, 300), holes: [] };
    // A corner: down the left side, then across. Closed up, it would also cut the diagonal.
    const carve: [number, number][] = [[60, 40], [60, 260], [260, 260]];
    const rows = fillAreas([area], { angleDeg: 0, spacing: 4, stitchLen: 40, carve: [carve] }).flat();
    const plain = fillAreas([area], { angleDeg: 0, spacing: 4, stitchLen: 40 }).flat();
    const near = (pts: [number, number][], x: (y: number) => number) => pts.filter((p) => p[1] > 60 && p[1] < 240 && Math.abs(p[0] - x(p[1])) < 1).length;
    expect(near(rows, () => 60)).toBeGreaterThan(40);
    const diagonal = (y: number) => 60 + ((y - 40) / 220) * 200;
    expect(near(rows, diagonal)).toBeLessThanOrEqual(near(plain, diagonal) + 2);
  });

  it('satin end spacing opens the column up towards its end', () => {
    const col = (densityEnd?: number) =>
      obj('s', { kind: 'satin', railA: { kind: 'polyline', points: [[0, 0], [600, 0]] }, railB: { kind: 'polyline', points: [[0, 40], [600, 40]] }, rungs: 'auto' }, {
        type: 'satin',
        params: { density: 4, densityEnd },
      });
    const even = stitched(col());
    const fading = stitched(col(16));
    expect(fading.length).toBeLessThan(even.length * 0.7);
    const firstHalf = fading.filter((p) => p[0] < 300).length;
    expect(firstHalf).toBeGreaterThan(fading.length * 0.6);
  });

  it('tartan lays stripes both ways, and the next seed fills other stripes', () => {
    const area = { outer: sq(0, 0, 400), holes: [] };
    const a = patternFill([area], { pattern: 'tartan', spacing: 20, stitchLen: 25, angleDeg: 0, seed: 1 });
    const b = patternFill([area], { pattern: 'tartan', spacing: 20, stitchLen: 25, angleDeg: 0, seed: 2 });
    expect(a.length).toBeGreaterThan(2);
    const ys = (ls: [number, number][][]) => new Set(ls.flat().filter((_, i) => i % 7 === 0).map((p) => Math.round(p[1] / 20)));
    expect([...ys(a)].join()).not.toBe([...ys(b)].join());
  });

  it('rounds one corner or all of them', () => {
    const g: Geometry = { kind: 'polygon', points: sq(0, 0, 200) };
    const one = roundVertex(g, 'p:0', 40) as { points: [number, number][] };
    expect(one.points.length).toBeGreaterThan(6);
    expect(one.points.some((p) => p[0] === 0 && p[1] === 0)).toBe(false);
    expect(one.points).toContainEqual([200, 0]);
    const all = roundCorners(g, 40) as { points: [number, number][] };
    expect(all.points.length).toBeGreaterThan(16);
    for (const p of all.points) expect(Math.hypot(p[0] - 100, p[1] - 100)).toBeLessThan(Math.hypot(100, 100) - 10);
  });

  it('edits single stitches of an opened stitch file', () => {
    const g: Geometry = { kind: 'stitches', data: [0, 0, CMD.JUMP, 0, 0, CMD.STITCH, 30, 0, CMD.STITCH, 60, 0, CMD.STITCH] };
    expect(listVertices(g).map((v) => v.key)).toEqual(['s:1', 's:2', 's:3']);
    const moved = moveVertex(g, 's:2', [30, 25]) as { data: number[] };
    expect(moved.data.slice(6, 9)).toEqual([30, 25, CMD.STITCH]);
    expect((deleteVertex(g, 's:2') as { data: number[] }).data).toHaveLength(9);
    expect((insertVertexAfter(g, 's:1', [15, 5]) as { data: number[] }).data.slice(6, 9)).toEqual([15, 5, CMD.STITCH]);
  });

  it('branching travels under the next object instead of trimming', () => {
    const base = createProject({ name: 'b', machine: 'brother', hoop: HOOPS[1], fabric: 'cotton-twill' });
    const threads = [{ id: 't1', name: 'Red', hex: '#c62828', chartCode: null }];
    // Two touching squares: the second is entered far from where the first ends.
    const a = obj('a', { kind: 'polygon', points: sq(0, 0, 200) });
    const b = obj('b', { kind: 'polygon', points: sq(200, 0, 400) });
    const trims = (objects: StitchObject[]) => generatePlan({ ...base, threads, objects, trimAbove: 30 }).trims;
    const plain = trims([a, { ...b, entry: [590, 390] }]);
    const branched = trims([{ ...a, branch: 'x' }, { ...b, branch: 'x', entry: [590, 390] }]);
    expect(branched).toBeLessThan(plain);
  });

  it('a drawn line becomes a motif cell, and lapped satin corners split at sharp turns', () => {
    const own = motifFromLine([[0, 0], [50, -40], [100, 0]])!;
    expect(own.pts[0]).toEqual([0, 0.5]);
    expect(own.pts[own.pts.length - 1]).toEqual([1, 0.5]);
    expect(motifFor('own', own).name).toBe('Your motif');
    expect(motifFor('wave').id).toBe('wave');
    const legs = lapLegs([[0, 0], [300, 0], [300, 300]], 40);
    expect(legs).toHaveLength(2);
    expect(legs[0][1][0]).toBe(320); // reaches past the corner
    expect(legs[1][0][1]).toBe(-20);
  });
});
