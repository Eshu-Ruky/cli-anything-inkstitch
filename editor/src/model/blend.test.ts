import { describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import sample from './harbor-club-badge.tatami.json';
import { colourBlend } from './blend';
import type { Project } from './types';

const badge = sample as unknown as Project;

describe('colour blend', () => {
  it('fades the fill out and a second-colour copy in, grouped, without extra underlay', () => {
    const fill = badge.objects.find((o) => o.type === 'tatami')!;
    const { base, top, threads } = colourBlend(fill, badge);
    expect(base.params.fadeTo).toBeGreaterThan(0);
    expect(base.params.fadeReverse).toBe(false);
    expect(top.params.fadeReverse).toBe(true);
    expect(top.thread).not.toBe(fill.thread);
    expect(threads.some((t) => t.id === top.thread)).toBe(true);
    expect(top.group).toBe(base.group);
    expect(top.advanced.underlay).toBe('none');
    // Both layers together sew about as many stitches as the fill alone.
    const one = generatePlan({ ...badge, objects: [fill] }).stitchCount;
    const two = generatePlan({ ...badge, threads, objects: [base, top] }).stitchCount;
    expect(two / one).toBeGreaterThan(0.6);
    expect(two / one).toBeLessThan(1.4);
  });
});
