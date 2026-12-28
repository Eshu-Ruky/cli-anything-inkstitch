import { describe, expect, it } from 'vitest';
import { generatePlan } from './plan';
import { keptStitches } from './kept';
import { encodeFormat } from '../export/export';
import sample from '../model/harbor-club-badge.tatami.json';
import type { Project, StitchObject } from '../model/types';
import { projectFromStitchFile } from '../importers/files';
import { stitchesToObjects } from '../importers/stitchToObjects';
import { rotateObject, scaleObject, translateObject } from '../model/transform';

function opened() {
  const p = JSON.parse(JSON.stringify(sample)) as Project;
  const dst = encodeFormat('DST', p, generatePlan(p));
  const file = projectFromStitchFile('badge.dst', dst);
  const objects = file.objects.flatMap(stitchesToObjects);
  return { file, editable: { ...file, source: 'design' as const, objects } };
}

const count = (p: Project) => generatePlan(p).stitchCount;

describe('kept stitches (Make editable keeps the stitches it came from)', () => {
  it('sews the same stitches right after Make editable', () => {
    const { file, editable } = opened();
    expect(editable.objects.every((o) => keptStitches(o) !== null)).toBe(true);
    expect(Math.abs(count(editable) - count(file))).toBeLessThanOrEqual(2);
  });

  it('keeps them through a move and a turn, and moves them with the part', () => {
    const { editable } = opened();
    const fill = editable.objects.find((o) => o.type === 'tatami')!;
    const moved = translateObject(fill, 50, -30);
    const before = keptStitches(fill)!;
    const after = keptStitches(moved)!;
    expect(after).not.toBeNull();
    expect(after[0]).toBe(before[0] + 50);
    expect(after[1]).toBe(before[1] - 30);
    const turned = rotateObject(moved, 30, 0, 0);
    const t = keptStitches(turned);
    expect(t).not.toBeNull();
    expect(t!.length).toBe(before.length);
  });

  it('restitches a part whose size or settings change', () => {
    const { editable } = opened();
    const fill = editable.objects.find((o) => o.type === 'tatami')!;
    expect(keptStitches(scaleObject(fill, 1.2, 1.2, 0, 0))).toBeNull();
    const reangled: StitchObject = { ...fill, params: { ...fill.params, angleDeg: ((fill.params.angleDeg ?? 0) + 40) % 180 } };
    expect(keptStitches(reangled)).toBeNull();
    expect(keptStitches({ ...fill, type: 'contour' })).toBeNull();
    expect(keptStitches({ ...fill, advanced: { ...fill.advanced, underlay: 'none' } })).toBeNull();
    // Colour, order and ties don't change the stitches.
    expect(keptStitches({ ...fill, thread: 'other', advanced: { ...fill.advanced, tieIn: false } })).not.toBeNull();
  });
});
