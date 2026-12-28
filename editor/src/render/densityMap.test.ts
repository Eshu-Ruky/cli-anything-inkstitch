import { describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import sample from '../model/harbor-club-badge.tatami.json';
import type { Project } from '../model/types';
import { densityColor, densityGrid, tooDenseShare } from './densityMap';

describe('density map', () => {
  const project = sample as unknown as Project;
  it('counts needle points per square millimetre', () => {
    const g = densityGrid(generatePlan(project))!;
    expect(g.cols).toBeGreaterThan(10);
    expect(g.max).toBeGreaterThan(1);
    expect(g.max).toBeLessThan(60);
    expect(tooDenseShare(g)).toBeLessThan(0.2);
  });

  it('colours light blue, normal green, too dense red', () => {
    expect(densityColor(0.5)[2]).toBeGreaterThan(200);
    expect(densityColor(3)[1]).toBeGreaterThan(150);
    expect(densityColor(12)[0]).toBeGreaterThan(200);
  });
});
