import { describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import { planToPattern } from '../export/export';
import { LONG_HOOPS } from '../presets';
import { pickPositions, planPositions, positionOffsets, positionProject, shiftOf, shiftWords } from './positions';
import { createProject } from './project';
import { CMD, type Geometry, type Project, type StitchObject } from './types';

const [small, big] = LONG_HOOPS;
const box = (x0: number, y0: number, x1: number, y1: number): Geometry => ({ kind: 'polygon', points: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]] });
const obj = (id: string, geometry: Geometry, extra: Partial<StitchObject> = {}): StitchObject => ({ id, name: id, type: 'tatami', thread: 't1', visible: true, locked: false, geometry, params: {}, advanced: { underlay: 'none' }, ...extra });
const project = (objects: StitchObject[]): Project => ({ ...createProject({ name: 't', machine: 'brother', hoop: { ...big }, fabric: 'cotton' }), threads: [{ id: 't1', name: 'Red', hex: '#C00000', chartCode: null }], objects });
const names = (p: Project, hoop = big) => planPositions(p, hoop)!.positions.map((q) => q.objects.map((o) => o.name));
/** Needle points of every position, moved back to where the design has them. */
const together = (p: Project, hoop = big) => {
  const plan = planPositions(p, hoop)!;
  return plan.positions.map((q) => {
    const st = generatePlan(positionProject(p, plan, q, hoop));
    const [dx, dy] = plan.turned ? [plan.center[0] + q.offset, plan.center[1]] : [plan.center[0], plan.center[1] + q.offset];
    return Array.from(st.cmds).flatMap((c, i) => (c === CMD.STITCH ? [[st.xs[i] + dx, st.ys[i] + dy]] : []));
  });
};

describe('hoops with fixed positions', () => {
  it('places them as the command line tool does', () => {
    expect(positionOffsets(small)).toEqual([-360, 0, 360]);
    expect(positionOffsets(big)).toEqual([-600, 0, 600]);
    expect(pickPositions([-600, 0, 600], 1800, 1500)).toEqual([1]);
    expect(pickPositions([-600, 0, 600], 1800, 2900)).toEqual([0, 2]);
    // The outer two of the small hoop share 280, enough on their own.
    expect(pickPositions([-360, 0, 360], 1000, 1700)).toEqual([0, 2]);
    expect(pickPositions([-600, 0, 600], 1800, 3100)).toEqual([]);
  });

  it('keeps every file inside the field, and nothing of the design is lost', () => {
    const p = project([obj('band', box(-600, -1400, 600, 1400), { params: { angleDeg: 0 } }), obj('line', { kind: 'polyline', points: [[-500, -1300], [500, 1300]] }, { type: 'satin', params: { width: 40 } })]);
    const plan = planPositions(p, big)!;
    expect(plan.positions.map((q) => q.letter)).toEqual(['a', 'c']);
    expect(plan.check).toEqual([]);
    for (const q of plan.positions) {
      const st = generatePlan(positionProject(p, plan, q, big));
      expect(st.bounds!.minY).toBeGreaterThanOrEqual(-900);
      expect(st.bounds!.maxY).toBeLessThanOrEqual(900);
    }
    const all = new Set(together(p).flat().map(([x, y]) => `${Math.round(x / 40)},${Math.round(y / 40)}`));
    const whole = generatePlan(p);
    const missed = Array.from(whole.cmds).filter((c, i) => {
      if (c !== CMD.STITCH) return false;
      const [x, y] = [Math.round(whole.xs[i] / 40), Math.round(whole.ys[i] / 40)];
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) if (all.has(`${x + a},${y + b}`)) return false;
      return true;
    });
    expect(missed).toHaveLength(0);
  });

  it('sews what lies on top in the same position as what it lies on, or a later one', () => {
    const under = obj('under', box(-600, -1400, 600, 1400));
    // A badge across the seam: in the first position, the second half of the fill would go over it.
    const p = project([under, obj('badge', box(-100, -150, 100, 150), { type: 'satin' })]);
    expect(names(p)).toEqual([['under (a)'], ['under (c)', 'badge']]);
  });

  it('shares out lines and patterns by their stitches, so they sew as drawn', () => {
    // Too tall for one position, and a ripple cut in two shapes would ripple round two middles.
    const p = project([obj('ripple', { kind: 'polygon', points: [[0, -1400], [500, 0], [0, 1400], [-500, 0]] }, { params: { fillPattern: 'ripple' } }), obj('tall', { kind: 'polyline', points: [[610, -1400], [610, 1400]] }, { type: 'run' })]);
    const plan = planPositions(p, big)!;
    expect(plan.positions.map((q) => q.objects.map((o) => o.type))).toEqual([['stitches', 'stitches'], ['stitches', 'stitches']]);
    expect(plan.check).toEqual([]);
    const whole = generatePlan(p);
    const at = new Set(together(p).flat().map((q) => q.join()));
    expect(Array.from(whole.cmds).every((c, i) => c !== CMD.STITCH || at.has(`${whole.xs[i]},${whole.ys[i]}`))).toBe(true);
  });

  it('takes a wide design with the hoop on its side, lettered as the machine holds it', () => {
    const p = project([obj('wide', box(-1400, -500, 1400, 500))]);
    const plan = planPositions(p, big)!;
    expect(plan.turned).toBe(true);
    // The left end of the design is at the bottom of the hoop.
    expect(plan.positions.map((q) => q.letter)).toEqual(['c', 'a']);
    const first = positionProject(p, plan, plan.positions[0], big);
    const st = generatePlan(first);
    const file = planToPattern(first, st);
    const ys = Array.from(file.ys);
    const xs = Array.from(file.xs);
    const middle = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
    const shift = shiftOf(st.bounds, true);
    expect(shift[0]).toBeCloseTo(middle[0], 0);
    expect(shift[1]).toBeCloseTo(middle[1], 0);
  });

  it('says so when the hoop cannot reach it all, and words the shift', () => {
    expect(planPositions(project([obj('huge', box(-900, -1400, 900, 1400))]), big)).toBeNull();
    expect(shiftWords([-35, 120])).toBe('12 mm down and 3.5 mm left');
    expect(shiftWords([0, 0])).toBeNull();
  });
});
