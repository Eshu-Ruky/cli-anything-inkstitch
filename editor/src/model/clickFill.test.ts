import { describe, expect, it } from 'vitest';
import { areaOfAreas } from '../engine/clip';
import type { StitchObject } from './types';
import { regionAt } from './clickFill';

const hoop = { width: 1300, height: 1800 };
const obj = (id: string, geometry: StitchObject['geometry'], type: StitchObject['type'] = 'run'): StitchObject =>
  ({ id, name: id, type, thread: 't', visible: true, locked: false, geometry, params: {}, advanced: {} }) as unknown as StitchObject;

describe('click-to-fill', () => {
  it('fills the area that lines close off, up to the middle of the lines', () => {
    // A triangle drawn as three separate lines.
    const objs = [
      obj('a', { kind: 'polyline', points: [[0, 0], [400, 0]] }),
      obj('b', { kind: 'polyline', points: [[400, 0], [200, 300]] }),
      obj('c', { kind: 'polyline', points: [[200, 300], [0, 0]] }),
    ];
    const r = regionAt(objs, [200, 100], hoop);
    expect(typeof r).toBe('object');
    const area = areaOfAreas([r as Exclude<typeof r, string>]);
    expect(area).toBeGreaterThan(60000 * 0.95);
    expect(area).toBeLessThan(60000 * 1.05);
  });

  it('closes small gaps, but not an open side', () => {
    const square = (gap: number) => [
      obj('a', { kind: 'polyline', points: [[0, 0], [300, 0], [300, 300], [0, 300], [0, gap]] }),
    ];
    expect(typeof regionAt(square(5), [150, 150], hoop)).toBe('object');
    expect(regionAt(square(150), [150, 150], hoop)).toBe('open');
  });

  it('leaves shapes inside as holes, and fills between two shapes', () => {
    const ring = (id: string, r: number) => obj(id, { kind: 'circle', cx: 0, cy: 0, r }, 'tatami');
    const r = regionAt([ring('out', 400), ring('in', 200)], [300, 0], hoop);
    expect(typeof r).toBe('object');
    const a = r as Exclude<typeof r, string>;
    expect(a.holes.length).toBe(1);
    const expected = Math.PI * (400 * 400 - 200 * 200);
    expect(Math.abs(areaOfAreas([a]) - expected) / expected).toBeLessThan(0.05);
  });

  it('a click on a line or outside every shape fills nothing', () => {
    const objs = [obj('c', { kind: 'circle', cx: 0, cy: 0, r: 300 }, 'tatami')];
    expect(regionAt(objs, [300, 0], hoop)).toBe('on-line');
    expect(regionAt(objs, [500, 500], hoop)).toBe('open');
  });
});
