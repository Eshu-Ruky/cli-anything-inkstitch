import { describe, expect, it } from 'vitest';
import { canTake, copyStyle, pasteStyle } from './style';
import type { StitchObject } from './types';

const ADV = { underlay: 'inherit' as const, pullComp: 'inherit' as const, tieIn: true, tieOff: true, trimBefore: false, trimAfter: false };
const base = (o: Partial<StitchObject> & Pick<StitchObject, 'id' | 'type' | 'geometry'>): StitchObject => ({
  name: o.id,
  thread: 't1',
  visible: true,
  locked: false,
  params: {},
  advanced: { ...ADV },
  ...o,
});

const fill = base({ id: 'fill', type: 'tatami', geometry: { kind: 'circle', cx: 0, cy: 0, r: 100 }, params: { angleDeg: 30, rowSpacing: 5, fillPattern: 'rows' }, advanced: { ...ADV, underlay: 'zigzag', pullComp: 3 } });
const square = base({ id: 'sq', type: 'satin', thread: 't2', geometry: { kind: 'polygon', points: [[0, 0], [200, 0], [200, 200], [0, 200]] }, params: { width: 40 } });
const line = base({ id: 'line', type: 'run', geometry: { kind: 'polyline', points: [[0, 0], [100, 0]] } });

describe('copy and paste stitch settings', () => {
  it('pastes the type and settings but keeps shape, thread and name', () => {
    const out = pasteStyle(square, copyStyle(fill)!);
    expect(out.type).toBe('tatami');
    expect(out.params.angleDeg).toBe(30);
    expect(out.advanced.underlay).toBe('zigzag');
    expect(out.geometry).toBe(square.geometry);
    expect(out.thread).toBe('t2');
    expect(out.name).toBe('sq');
  });

  it("keeps a line's own type when it can't be a fill", () => {
    expect(canTake(line, 'tatami')).toBe(false);
    const out = pasteStyle(line, copyStyle(fill)!);
    expect(out.type).toBe('run');
    expect(out.advanced.pullComp).toBe(3);
  });

  it('gives a line turned into satin a width', () => {
    const satinLine = base({ id: 'sl', type: 'satin', geometry: line.geometry, params: {} });
    const out = pasteStyle(line, copyStyle(satinLine)!);
    expect(out.type).toBe('satin');
    expect(out.params.width).toBe(30);
  });

  it('copies, not shares, the settings', () => {
    const style = copyStyle(fill)!;
    const out = pasteStyle(square, style);
    out.params.angleDeg = 90;
    expect(fill.params.angleDeg).toBe(30);
    expect(style.params.angleDeg).toBe(30);
  });
});
