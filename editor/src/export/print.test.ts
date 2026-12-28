import { describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import sample from '../model/harbor-club-badge.tatami.json';
import type { Project } from '../model/types';
import { sewingOrder, templatePage, templatePdf } from './print';

const project = sample as unknown as Project;
const plan = generatePlan(project);

describe('print', () => {
  it('lists every sewn object in order with its color stop', () => {
    const rows = sewingOrder(project, plan);
    const sewn = plan.objectStats.filter((s) => s.stitches > 0);
    expect(rows).toHaveLength(sewn.length);
    expect(rows.map((r) => r.n)).toEqual(rows.map((_, i) => i + 1));
    expect(rows.reduce((t, r) => t + r.stitches, 0)).toBe(sewn.reduce((t, s) => t + s.stitches, 0));
    // Color stops start at 1 and only ever go up by one, when the thread changes.
    expect(rows[0].color).toBe(1);
    rows.slice(1).forEach((r, i) => expect(r.color - rows[i].color).toBe(r.thread === rows[i].thread ? 0 : 1));
    expect(rows.every((r) => r.type.length > 0)).toBe(true);
  });

  it('picks A4, turns it for wide designs, and grows the page for very large ones', () => {
    expect(templatePage(100, 100)).toEqual({ w: 210, h: 297, custom: false });
    expect(templatePage(230, 120)).toEqual({ w: 297, h: 210, custom: false });
    const big = templatePage(400, 300);
    expect(big.custom).toBe(true);
    expect(big.w).toBeGreaterThanOrEqual(400 + 30);
  });

  it('makes a life-size template PDF', async () => {
    const pdf = await templatePdf(project, plan, null);
    expect(new TextDecoder().decode(pdf.slice(0, 5))).toBe('%PDF-');
  });
});
