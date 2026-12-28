import { describe, expect, it } from 'vitest';
import { THREAD_CHARTS } from '.';
import { nearestSwatch, searchSwatches, swatchesFor } from './threadPalettes';

describe('thread colors', () => {
  it('offers a full colour card on every chart', () => {
    for (const { id } of THREAD_CHARTS) {
      const list = swatchesFor(id);
      expect(list.length, id).toBeGreaterThanOrEqual(['brother', 'janome', 'viking'].includes(id) ? 29 : 100);
      expect(new Set(list.map((s) => `${s.code}${s.hex}`)).size).toBe(list.length);
    }
  });

  it('gives brand thread numbers', () => {
    expect(swatchesFor('madeira').find((s) => s.code === '1000')?.name).toBe('Black');
    expect(swatchesFor('isacord').filter((s) => s.code).length).toBeGreaterThan(350);
    expect(swatchesFor('sulky').find((s) => s.code === '1001')?.name).toBe('Bright White');
    expect(swatchesFor('brother').find((s) => s.name === 'Prussian Blue')?.code).toBe('1');
    expect(swatchesFor('janome').filter((s) => s.code).length).toBe(78);
  });

  it('starts like a color card: whites first', () => {
    const [h] = swatchesFor('madeira');
    expect(parseInt(h.hex.slice(1, 3), 16)).toBeGreaterThan(200);
  });

  it('finds the closest colour and searches by number or name', () => {
    expect(nearestSwatch('#28292A', 'madeira').code).toBe('1000');
    expect(nearestSwatch('#D01020', 'madeira').hex).toMatch(/^#[A-F0-9]{6}$/);
    expect(searchSwatches(swatchesFor('madeira'), '1000').some((s) => s.code === '1000')).toBe(true);
    expect(searchSwatches(swatchesFor('madeira'), 'black').length).toBeGreaterThan(0);
  });
});
