import { describe, expect, it } from 'vitest';
import { CMD, type StitchPlan } from '../model/types';
import { puffSides } from './puffLook';

/** A plan of stitches through these points. */
const through = (...pts: [number, number][]) => ({ xs: pts.map((p) => p[0]), ys: pts.map((p) => p[1]), cmds: pts.map(() => CMD.STITCH) }) as unknown as StitchPlan;

describe('puff look', () => {
  it('is bright towards the top left and dark at the other end, whichever way the stitch goes', () => {
    for (const [a, b] of [[[0, 0], [60, 0]], [[60, 0], [0, 0]]] as [[number, number], [number, number]][]) {
      const sides = puffSides(through(a, b), 1);
      expect(sides.filter((s) => s.x0 === 0).every((s) => s.light > 0)).toBe(true);
      expect(sides.filter((s) => s.x0 === 60).every((s) => s.light < 0)).toBe(true);
      // A slope runs inwards from the edge and stays in its half.
      for (const s of sides) expect(Math.abs(s.x1 - s.x0)).toBeLessThan(30);
    }
  });

  it('leaves the middle of a split stitch flat', () => {
    const plan = through([0, 0], [60, 0], [120, 0], [0, 4]);
    expect(puffSides(plan, 1).every((s) => s.x0 === 0)).toBe(true);
    expect(puffSides(plan, 2).every((s) => s.x0 === 120)).toBe(true);
  });

  it('does not shade the short stitches of an end cap', () => {
    expect(puffSides(through([0, 0], [0, 15]), 1)).toEqual([]);
  });
});
