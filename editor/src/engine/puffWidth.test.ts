import { describe, expect, it } from 'vitest';
import sample from '../model/harbor-club-badge.tatami.json';
import type { Project, StitchObject } from '../model/types';
import { generatePlan } from './plan';
import { checkWarnings, columnWidth } from './warnings';

const bar = (id: string, w: number, puff = true): StitchObject => ({
  id,
  name: id,
  type: 'satin',
  thread: 't1',
  visible: true,
  locked: false,
  geometry: { kind: 'polygon', points: [[0, 0], [400, 0], [400, w], [0, w]] },
  params: puff ? { puff: true } : {},
  advanced: {},
});
const project = (objects: StitchObject[]) => ({ ...(JSON.parse(JSON.stringify(sample)) as Project), objects });
const puffWarnings = (objects: StitchObject[]) => {
  const p = project(objects);
  return checkWarnings(p, generatePlan(p)).filter((w) => w.kind === 'puff-width');
};

describe('3D puff column width', () => {
  it('measures a long column as its width', () => {
    expect(columnWidth(bar('a', 60), 'cotton')).toBeGreaterThan(50);
    expect(columnWidth(bar('a', 60), 'cotton')).toBeLessThan(62);
  });

  it('warns only for puff columns too wide or too thin for the foam', () => {
    expect(puffWarnings([bar('ok', 60)])).toEqual([]);
    expect(puffWarnings([bar('wide', 300)]).map((w) => w.title)).toEqual(['Too wide for 3D puff']);
    expect(puffWarnings([bar('thin', 20)]).map((w) => w.title)).toEqual(['Too thin for 3D puff']);
    expect(puffWarnings([bar('flat', 300, false)])).toEqual([]);
  });
});
