import { describe, expect, it } from 'vitest';
import type { ProjectSummary } from './db';
import { searchDesigns } from './search';

const d = (name: string, stitchCount: number, w: number, h: number, threads: string[], updatedAt: number): ProjectSummary => ({
  id: name,
  name,
  updatedAt,
  stitchCount,
  hoop: { width: 1000, height: 1000 },
  isStitchFile: false,
  size: { w, h },
  threads,
});

const list = [
  d('Harbor badge', 12000, 800, 600, ['Navy 1043 #1f2a44', 'Gold 1025 #d4a017'], 3),
  d('Small heart', 2500, 300, 280, ['Red 1147 #c62828'], 2),
  d('Jacket back', 60000, 2500, 2000, ['Black #111111', 'Gold #d4a017'], 1),
];

describe('design search', () => {
  it('matches name, thread colours and numbers', () => {
    expect(searchDesigns(list, 'heart').map((p) => p.name)).toEqual(['Small heart']);
    expect(searchDesigns(list, 'gold').map((p) => p.name)).toEqual(['Harbor badge', 'Jacket back']);
    expect(searchDesigns(list, '1147').map((p) => p.name)).toEqual(['Small heart']);
    expect(searchDesigns(list, 'gold navy').map((p) => p.name)).toEqual(['Harbor badge']);
  });

  it('filters by size and stitch count', () => {
    expect(searchDesigns(list, '<50mm').map((p) => p.name)).toEqual(['Small heart']);
    expect(searchDesigns(list, '>100mm').map((p) => p.name)).toEqual(['Jacket back']);
    expect(searchDesigns(list, '>10k <20000').map((p) => p.name)).toEqual(['Harbor badge']);
    expect(searchDesigns(list, '<4in gold').map((p) => p.name)).toEqual(['Harbor badge']);
  });

  it('sorts', () => {
    expect(searchDesigns(list, '', 'most-stitches')[0].name).toBe('Jacket back');
    expect(searchDesigns(list, '', 'smallest')[0].name).toBe('Small heart');
    expect(searchDesigns(list, '', 'name')[0].name).toBe('Harbor badge');
    expect(searchDesigns(list, '')[0].name).toBe('Harbor badge');
  });
});
