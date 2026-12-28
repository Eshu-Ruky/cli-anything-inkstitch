import { describe, expect, it } from 'vitest';
import type { Area } from './geom';
import { generateObject, orderParts, repeatPath } from './objects';
import { dropShortStitches } from './plan';
import type { StitchObject } from '../model/types';

const sq = (x: number): Area => ({ outer: [[x, 0], [x + 50, 0], [x + 50, 100], [x, 100]], holes: [] });

describe('run lines sewn more than once, letter order, shortest stitch', () => {
  it('backtrack ends where it began; repeat goes there, back and there again', () => {
    const line: [number, number][] = [[0, 0], [10, 0], [20, 0]];
    expect(repeatPath(line, 2)).toEqual([[0, 0], [10, 0], [20, 0], [10, 0], [0, 0]]);
    expect(repeatPath(line, 3)).toEqual([[0, 0], [10, 0], [20, 0], [10, 0], [0, 0], [10, 0], [20, 0]]);
    const run: StitchObject = { id: 'r', name: 'Run', type: 'run', thread: 't', visible: true, locked: false, geometry: { kind: 'polyline', points: [[0, 0], [300, 0]] }, params: { pathRepeat: 'backtrack' }, advanced: {} };
    const pts = (generateObject(run, 'cotton', null)[0] as { pts: [number, number][] }).pts;
    expect(pts[0]).toEqual(pts[pts.length - 1]);
    expect(Math.max(...pts.map((p) => p[0]))).toBe(300);
  });

  it('orders letters left to right, right to left or from the middle', () => {
    const areas = [sq(200), sq(0), sq(400), sq(100), sq(300)];
    const xs = (o: Parameters<typeof orderParts>[1]) => orderParts(areas, o).map((a) => a.outer[0][0]);
    expect(xs('ltr')).toEqual([0, 100, 200, 300, 400]);
    expect(xs('rtl')).toEqual([400, 300, 200, 100, 0]);
    expect(xs('center')).toEqual([200, 100, 300, 0, 400]);
  });

  it('merges stitches shorter than the minimum, keeping both ends', () => {
    const pts: [number, number][] = [[0, 0], [3, 0], [6, 0], [20, 0], [22, 0], [40, 0], [41, 0]];
    expect(dropShortStitches(pts, 10)).toEqual([[0, 0], [20, 0], [41, 0]]);
  });
});
