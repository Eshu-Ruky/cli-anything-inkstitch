import { describe, expect, it } from 'vitest';
import type { StitchObject } from '../model/types';
import { generateObject, puffCap } from './objects';

const satin = (puff: boolean): StitchObject =>
  ({
    id: 's',
    name: 'Satin',
    type: 'satin',
    thread: 't',
    visible: true,
    locked: false,
    geometry: { kind: 'polyline', points: [[0, 0], [400, 0]] },
    params: { width: 50, puff: puff || undefined },
    advanced: { underlay: 'inherit', pullComp: 'inherit', tieIn: true, tieOff: true, trimBefore: false, trimAfter: false },
  }) as StitchObject;

describe('3D puff satin', () => {
  it('is denser, has no underlay, and closes both open ends', () => {
    const plain = generateObject(satin(false), 'cotton-twill', null);
    const puff = generateObject(satin(true), 'cotton-twill', null);
    type Run = { pts: [number, number][]; underlay?: boolean };
    const runs = (ps: typeof plain) => ps.filter((p): p is Run & typeof p => 'pts' in p) as Run[];
    expect(runs(puff).some((p) => p.underlay)).toBe(false);
    const count = (ps: typeof plain) => runs(ps).filter((p) => !p.underlay).reduce((n, p) => n + p.pts.length, 0);
    expect(count(puff)).toBeGreaterThan(count(plain) * 1.3);
    // Cap stitches run along the column (x) at both ends, inside the first and last 1.5 mm.
    const pts = runs(puff)[runs(puff).length - 1].pts;
    const nearStart = pts.filter((p) => p[0] > 5 && p[0] <= 16);
    const nearEnd = pts.filter((p) => p[0] < 395 && p[0] >= 384);
    expect(nearStart.length).toBeGreaterThan(5);
    expect(nearEnd.length).toBeGreaterThan(5);
  });

  it('a cap zigzags across the end edge, reaching 1.5 mm in', () => {
    const cap = puffCap([0, -25], [0, 25], [40, -25], [40, 25], 2.5);
    expect(cap[0]).toEqual([0, -25]);
    expect(cap[cap.length - 1]).toEqual([0, 25]);
    expect(Math.max(...cap.map((p) => p[0]))).toBeCloseTo(15, 0);
  });
});
