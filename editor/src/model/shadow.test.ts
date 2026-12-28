import { describe, expect, it } from 'vitest';
import { areaOfAreas } from '../engine/clip';
import { areasOf } from '../engine/geom';
import { shadowOf } from './shadow';
import type { StitchObject } from './types';

const square = (id: string, x: number, size: number): StitchObject => ({
  id, name: 'Square', type: 'tatami', thread: 't1', visible: true, locked: false,
  geometry: { kind: 'polygon', points: [[x, 0], [x + size, 0], [x + size, size], [x, size]] },
  params: {}, advanced: {},
});

describe('shadowOf', () => {
  it('keeps only the part that shows, tucked 0.4 mm under the shape', () => {
    const sh = shadowOf([square('a', 0, 200)], { direction: 'down-right', distance: 15, thread: 't2', id: 's' })!;
    expect(sh.type).toBe('satin'); // a 1.5 mm edge sews as satin
    expect(sh.thread).toBe('t2');
    // An L of width 1.5 + 0.4 mm on two sides of a 20 mm square.
    const a = areaOfAreas(areasOf(sh.geometry));
    expect(a).toBeGreaterThan(2 * 196 * 19 * 0.9);
    expect(a).toBeLessThan(2 * 215 * 19 * 1.05);
  });
  it('wide shadows sew as tatami, and nothing comes back for a zero offset', () => {
    expect(shadowOf([square('a', 0, 200)], { direction: 'up-left', distance: 50, thread: 't2', id: 's' })!.type).toBe('tatami');
    expect(shadowOf([square('a', 0, 200)], { direction: 'up-left', distance: 0, thread: 't2', id: 's' })).toBeNull();
  });
  it('one shadow for several shapes, cut away under all of them', () => {
    const sh = shadowOf([square('a', 0, 100), square('b', 100, 100)], { direction: 'down-right', distance: 15, thread: 't2', id: 's' })!;
    expect(sh.name).toBe('Shadow');
    const a = areaOfAreas(areasOf(sh.geometry));
    expect(a).toBeLessThan(2 * 215 * 19 * 1.05); // no shadow of the left square on the right one
  });
});
