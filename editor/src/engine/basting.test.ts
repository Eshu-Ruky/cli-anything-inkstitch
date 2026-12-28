import { describe, expect, it } from 'vitest';
import sample from '../model/harbor-club-badge.tatami.json';
import { CMD, type Project } from '../model/types';
import { BASTING_MARGIN, bastingBox } from './basting';
import { generatePlan } from './plan';

const badge = sample as unknown as Project;

describe('basting box', () => {
  it('is off unless asked for', () => {
    expect(bastingBox(badge)).toBeNull();
  });

  it('sews a loop of long stitches around the design first, then trims', () => {
    const p = { ...badge, basting: true };
    const box = bastingBox(p)!;
    expect(box[0]).toEqual(box[box.length - 1]);
    const plain = generatePlan(badge);
    const plan = generatePlan(p);
    expect(plan.stitchCount).toBeGreaterThan(plain.stitchCount);
    expect(plan.colorChanges).toBe(plain.colorChanges);
    // The first stitches belong to no object and lie outside the design.
    const first = plan.cmds.findIndex((c) => c === CMD.STITCH);
    expect(plan.obj[first]).toBe(-1);
    expect(plan.bounds!.minX).toBeLessThanOrEqual(plain.bounds!.minX - BASTING_MARGIN + 30);
    const trimAt = plan.cmds.indexOf(CMD.TRIM);
    expect(plan.obj.slice(first, trimAt).every((o) => o === -1)).toBe(true);
  });

  it('stays inside the hoop', () => {
    const p = { ...badge, basting: true, hoop: { id: 'tiny', width: 900, height: 900 } };
    for (const [x, y] of bastingBox(p)!) {
      expect(Math.abs(x)).toBeLessThanOrEqual(450);
      expect(Math.abs(y)).toBeLessThanOrEqual(450);
    }
  });
});
