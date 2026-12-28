import { describe, expect, it } from 'vitest';
import { generatePlan } from './plan';
import { generateObject, resolveParams } from './objects';
import { cutAngle, cuts, CUT_NEEDLES } from './cutwork';
import { knotPoints, scatterKnots } from './knots';
import { middleOf, rippleLines } from './ripple';
import { areasOf, dist, distToSegment, pointInArea, type Area, type P } from './geom';
import { checkWarnings } from './warnings';
import { removeHiddenStitches } from './hidden';
import { cutworkObjects } from '../model/cutwork';
import { createProject } from '../model/project';
import { rotateObject, scaleObject, translateObject } from '../model/transform';
import { flipObject } from '../model/arrange';
import { CMD, type Geometry, type Project, type StitchObject, type StitchPlan } from '../model/types';
import { HOOPS } from '../presets';

const obj = (id: string, geometry: Geometry, extra: Partial<StitchObject> = {}): StitchObject => ({
  id, name: id, type: 'tatami', thread: 't1', visible: true, locked: false, geometry, params: {}, advanced: {}, ...extra,
});
const square = (s: number, hole = 0): Geometry => ({
  kind: 'polygon',
  points: [[-s, -s], [s, -s], [s, s], [-s, s]],
  ...(hole ? { holes: [[[-hole, -hole], [-hole, hole], [hole, hole], [hole, -hole]]] } : {}),
});
const project = (objects: StitchObject[], extra: Partial<Project> = {}): Project => {
  const p = createProject({ name: 't', machine: 'brother', hoop: HOOPS[2], fabric: 'cotton' });
  return { ...p, threads: [{ id: 't1', name: 'Red', hex: '#C00000', chartCode: null }], objects, ...extra };
};
/** Every sewn stitch, as its two ends. */
const stitches = (plan: StitchPlan): [P, P][] => {
  const out: [P, P][] = [];
  for (let i = 1; i < plan.cmds.length; i++) if (plan.cmds[i] === CMD.STITCH) out.push([[plan.xs[i - 1], plan.ys[i - 1]], [plan.xs[i], plan.ys[i]]]);
  return out;
};
const edgeDist = (p: P, a: Area[]) => Math.min(...a.flatMap((x) => [x.outer, ...x.holes]).flatMap((r) => r.map((q, i) => distToSegment(p, q, r[(i + 1) % r.length]))));

describe('trapunto', () => {
  const shape = square(250, 90);
  /** Stitches that run neither along a row (angle 0) nor along the outline. */
  const across = (o: StitchObject) => {
    const areas = areasOf(o.geometry);
    return stitches(generatePlan(project([o]))).filter(([a, b]) => Math.abs(a[1] - b[1]) > 2 && !(edgeDist(a, areas) < 8 && edgeDist(b, areas) < 8 && edgeDist([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], areas) < 8));
  };
  it('sews nothing across the open fabric, where the same open rows without it do', () => {
    const params = { angleDeg: 0, rowSpacing: 20 };
    expect(across(obj('plain', shape, { params })).length).toBeGreaterThan(5);
    expect(across(obj('trapunto', shape, { params: { ...params, trapunto: true } }))).toHaveLength(0);
  });
  it('still sews every row, and has no underlay', () => {
    const o = obj('t', shape, { params: { angleDeg: 0, trapunto: true } });
    const rows = new Set(stitches(generatePlan(project([o]))).filter(([a, b]) => a[1] === b[1] && Math.abs(a[0] - b[0]) > 10).map(([a]) => a[1]));
    expect(rows.size).toBeGreaterThanOrEqual(24);
    expect(resolveParams(o, 'cotton')).toMatchObject({ underlay: 'none', underlay2: 'none', rowSpacing: 20 });
    expect(resolveParams({ ...o, params: {} }, 'cotton').underlay).not.toBe('none');
  });
  it('keeps open patterns to the edge too', () => {
    const o = obj('t', shape, { params: { fillPattern: 'lines', angleDeg: 0, patternSpacing: 30, trapunto: true } });
    expect(across(o)).toHaveLength(0);
  });
});

describe('ripple', () => {
  const circle: Geometry = { kind: 'circle', cx: 40, cy: -20, r: 200 };
  const o = (extra: Partial<StitchObject> = {}, geometry: Geometry = circle) => obj('r', geometry, { params: { fillPattern: 'ripple' }, ...extra });
  it('is one line without a jump that ends in the middle', () => {
    const plan = generatePlan(project([o()]));
    expect(plan.trims).toBe(0);
    expect(plan.jumps).toBe(1);
    const pts = (generateObject(o(), 'cotton', null)[0] as { pts: P[] }).pts;
    expect(Math.min(dist(pts[0], [40, -20]), dist(pts[pts.length - 1], [40, -20]))).toBeLessThan(5);
  });
  it('keeps its rings no further apart than the spacing', () => {
    const [line] = rippleLines(areasOf(circle), 20);
    const right = line.filter(([, y], i) => i > 0 && line[i - 1][1] <= -20 && y > -20).map((p) => p[0]);
    const gaps = right.slice(1).map((x, i) => right[i] - x);
    expect(right.length).toBeGreaterThan(8);
    expect(Math.max(...gaps)).toBeLessThan(22);
  });
  it('closes in on the chosen point, and the point follows the shape', () => {
    const moved = o({ center: [120, -20] });
    const ends = (x: StitchObject) => (generateObject(x, 'cotton', null)[0] as { pts: P[] }).pts;
    const near = (x: StitchObject, c: P) => Math.min(dist(ends(x)[0], c), dist(ends(x)[ends(x).length - 1], c));
    expect(near(moved, [120, -20])).toBeLessThan(5);
    expect(translateObject(moved, 10, 5).center).toEqual([130, -15]);
    expect(scaleObject(moved, 2, 2, 40, -20).center).toEqual([200, -20]);
    expect(rotateObject(moved, 90, 40, -20).center).toEqual([40, -100]);
    expect(flipObject(moved, 'horizontal', 40, -20).center).toEqual([-40, -20]);
  });
  it('stays inside a shape with a hole, and goes round the hole', () => {
    const g = square(200, 60);
    const areas = areasOf(g);
    const bad = stitches(generatePlan(project([o({}, g)]))).filter(([a, b]) => {
      const m: P = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      return !areas.some((x) => pointInArea(m, x)) && edgeDist(m, areas) > 3;
    });
    expect(bad).toHaveLength(0);
  });
  it('finds a middle inside a shape whose centre of mass is outside', () => {
    const horseshoe: Area = { outer: [[0, 0], [300, 0], [300, 300], [240, 300], [240, 60], [60, 60], [60, 300], [0, 300]], holes: [] };
    expect(pointInArea(middleOf(horseshoe), horseshoe)).toBe(true);
  });
});

describe('French knots', () => {
  it('piles thread in a ring round an open dimple', () => {
    const pts = knotPoints([0, 0], 25);
    expect(pts[0]).toEqual([0, 0]);
    expect(pts[pts.length - 1]).toEqual([0, 0]);
    expect(Math.max(...pts.map((p) => Math.hypot(...p)))).toBeCloseTo(12.5, 5);
    // Between its ends no stitch crosses the dimple.
    for (let i = 2; i < pts.length - 1; i++) if (Math.hypot(...pts[i - 1]) > 1 && Math.hypot(...pts[i]) > 1) expect(distToSegment([0, 0], pts[i - 1], pts[i])).toBeGreaterThan(2);
  });
  it('sews a line of knots with no thread between them', () => {
    const line = obj('k', { kind: 'polyline', points: [[0, 0], [300, 0]] }, { type: 'run', params: { runStyle: 'knot', knotSpacing: 50 } });
    expect(generateObject(line, 'cotton', null)).toHaveLength(7);
    const middles = stitches(generatePlan(project([line]))).filter(([a, b]) => Math.abs(a[0] - b[0]) > 27);
    expect(middles).toHaveLength(0);
    // Small knots close together are within a stitch of each other, and still stay apart.
    const tight = generatePlan(project([{ ...line, params: { runStyle: 'knot', styleWidth: 15, knotSpacing: 15 } }]));
    expect(tight.jumps).toBe(21);
  });
  it('scatters knots inside the shape, apart, and the same way each time', () => {
    const areas = areasOf(square(200, 50));
    const at = scatterKnots(areas, 25, 40, 3);
    expect(at.length).toBeGreaterThan(40);
    for (const p of at) expect(areas.some((a) => pointInArea(p, a)) && edgeDist(p, areas) >= 12).toBe(true);
    for (let i = 0; i < at.length; i++) for (let j = 0; j < i; j++) expect(dist(at[i], at[j])).toBeGreaterThanOrEqual(40);
    expect(scatterKnots(areas, 25, 40, 3)).toEqual(at);
    expect(scatterKnots(areas, 25, 40, 4)).not.toEqual(at);
  });
  it('does not set off the needle warnings at its usual size', () => {
    const p = project([obj('k', square(200), { params: { fillPattern: 'knots' } })]);
    expect(checkWarnings(p, generatePlan(p))).toEqual([]);
  });
});

describe('cutwork', () => {
  const made = (g: Geometry, bridges = 0, type: StitchObject['type'] = 'tatami') => {
    const c = cutworkObjects([obj('s', g, { type })], project([]).threads, bridges);
    return project(c.objects, { threads: c.threads });
  };
  const circle: Geometry = { kind: 'circle', cx: 0, cy: 0, r: 200 };
  const cutLength = (p: Project) => stitches(generatePlan(p)).reduce((s, [a, b]) => s + dist(a, b), 0);
  /** Direction of each stitch against the range of the needle that sews it. */
  const wrong = (p: Project, turn = 0) => {
    const plan = generatePlan(p);
    let n = 0;
    for (let i = 1; i < plan.cmds.length; i++) {
      if (plan.cmds[i] !== CMD.STITCH) continue;
      const a = (cutAngle([plan.xs[i - 1], plan.ys[i - 1]], [plan.xs[i], plan.ys[i]]) + turn) % 180;
      const needle = CUT_NEEDLES[p.objects[plan.obj[i]].params.cutNeedle! - 1];
      // Whole 0.1 mm points turn a 1 mm stitch by a few degrees.
      if (![-7, -4, 0, 4, 7].some((d) => cuts(CUT_NEEDLES.indexOf(needle) + 1, (a + d + 180) % 180))) n++;
    }
    return n;
  };
  it('covers every direction, one needle at least', () => {
    for (let a = 0; a < 180; a++) expect([1, 2, 3, 4].some((n) => cuts(n, a))).toBe(true);
    expect([cuts(4, 90), cuts(2, 0), cuts(2, 90), cuts(4, 0)]).toEqual([true, true, false, false]);
  });
  it('gives each needle its own colour and only its own directions', () => {
    const p = made(circle);
    const plan = generatePlan(p);
    expect(plan.colorBlocks).toHaveLength(4);
    expect(new Set(plan.colorBlocks).has('t1')).toBe(false);
    expect(wrong(p)).toBe(0);
    // All the way round, plus the few degrees where two needles overlap.
    expect(cutLength(p)).toBeGreaterThan(2 * Math.PI * 200 * 0.98);
    expect(cutLength(p)).toBeLessThan(2 * Math.PI * 200 * 1.12);
  });
  it('sorts the cuts again when the group is turned, or the machine holds it turned', () => {
    const p = made({ kind: 'polygon', points: [[-300, -40], [300, -40], [300, 40], [-300, 40]] });
    const needles = (q: Project) => generatePlan(q).colorBlocks.map((id) => q.threads.find((t) => t.id === id)!.name);
    const long = (q: Project) => {
      const plan = generatePlan(q);
      return [...plan.objectStats].sort((a, b) => b.stitches - a.stitches)[0].id;
    };
    expect(needles(p)).toEqual(['Cutting needle 2', 'Cutting needle 4']);
    expect(p.objects.find((o) => o.id === long(p))!.params.cutNeedle).toBe(2);
    const turned = { ...p, objects: p.objects.map((o) => rotateObject(o, 90, 0, 0)) };
    expect(turned.objects.find((o) => o.id === long(turned))!.params.cutNeedle).toBe(4);
    const held = { ...p, hoopTurned: true };
    expect(held.objects.find((o) => o.id === long(held))!.params.cutNeedle).toBe(4);
    expect(wrong(held, 90)).toBe(0);
  });
  it('leaves the bridges uncut', () => {
    const whole = cutLength(made(square(200)));
    const p = made(square(200), 4);
    expect(whole - cutLength(p)).toBeCloseTo(60, -1);
    expect(stitches(generatePlan(p)).every(([a, b]) => dist(a, b) < 12)).toBe(true);
  });
  it('never puts a sewing thread into a cutting needle', () => {
    const threads = [{ id: 't1', name: 'Crimson', hex: CUT_NEEDLES[0].hex.toUpperCase(), chartCode: null }];
    const c = cutworkObjects([obj('s', circle)], threads, 0);
    expect(c.objects.some((o) => o.thread === 't1')).toBe(false);
    // A second cut uses the same four needles.
    expect(cutworkObjects([obj('s2', circle)], c.threads, 0).threads).toHaveLength(5);
  });
});

it('open fills hide nothing under them', () => {
  const under = obj('under', square(200));
  const cut = (params: StitchObject['params']) => removeHiddenStitches([under, obj('top', square(150), { params })])[0] !== under;
  expect(cut({})).toBe(true);
  expect(cut({ trapunto: true })).toBe(false);
  expect(cut({ fillPattern: 'ripple' })).toBe(false);
  expect(cut({ fillPattern: 'knots' })).toBe(false);
});
