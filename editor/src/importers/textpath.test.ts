import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { geometryBounds } from '../engine/geom';
import { scaleObject } from '../model/transform';
import type { Pt } from '../model/types';
import { defaultTextSpec, layoutText, loadFont, makeTextObject, pathMap, pathMiddle } from './lettering';

const diskFetch = async (url: string) => {
  const file = url.split('/').pop()!;
  const buf = readFileSync(resolve(__dirname, '../../public/lettering', file));
  return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) as ArrayBuffer;
};

describe('text on a line', () => {
  it('a straight line gives the same letters as straight text', async () => {
    const font = await loadFont('geist', diskFetch);
    const flat = layoutText(font, defaultTextSpec(0, 0, 'LINE'));
    const on = layoutText(font, { ...defaultTextSpec(0, 0, 'LINE'), path: [[-2000, 0], [2000, 0]] });
    const a = geometryBounds(flat)!;
    const b = geometryBounds(on)!;
    expect(Math.abs(a.minX - b.minX)).toBeLessThan(3);
    expect(Math.abs(a.maxX - b.maxX)).toBeLessThan(3);
    expect(Math.abs(a.minY - b.minY)).toBeLessThan(3);
  });

  it('maps along and across the line, and runs on past the end', () => {
    const at = pathMap([[0, 0], [100, 0], [100, 100]]);
    // Middle of a 200-long L is its corner (smoothing pulls it in a little).
    const [mx, my] = pathMiddle([[0, 0], [100, 0], [100, 100]]);
    expect(Math.hypot(mx - 100, my)).toBeLessThan(25);
    // Above a left-to-right line is up the screen (y < 0).
    const [, y0] = at(-90, -10);
    expect(y0).toBeLessThan(0);
    // Past the end it keeps going down the last leg.
    const [ex, ey] = at(150, 0);
    expect(Math.abs(ex - 100)).toBeLessThan(1);
    expect(ey).toBeGreaterThan(140);
  });

  it('letters follow an arch: the first and last letters lean outward', async () => {
    const font = await loadFont('geist', diskFetch);
    const arch: Pt[] = [];
    for (let a = 180; a >= 0; a -= 10) arch.push([Math.round(600 * Math.cos((a * Math.PI) / 180)), Math.round(-600 * Math.sin((a * Math.PI) / 180))]);
    const mid = pathMiddle(arch);
    const path = arch.map(([x, y]) => [x - mid[0], y - mid[1]] as Pt);
    const g = layoutText(font, { ...defaultTextSpec(0, 0, 'IIIIIIIIIII'), spacing: 60, path });
    const b = geometryBounds(g)!;
    // Straight, the text would be about 100 tall; on the arch it spans far more height.
    expect(b.maxY - b.minY).toBeGreaterThan(250);
    const below = layoutText(font, { ...defaultTextSpec(0, 0, 'IIIIIIIIIII'), spacing: 60, path, pathBelow: true });
    expect(geometryBounds(below)!.maxY).toBeGreaterThan(b.maxY);
  });

  it('scaling lettering on a line scales the line too', async () => {
    const font = await loadFont('geist', diskFetch);
    const spec = { ...defaultTextSpec(0, 0, 'AB'), path: [[-500, 0], [0, -200], [500, 0]] as Pt[] };
    const o = makeTextObject(spec, layoutText(font, spec), 't1');
    const s = scaleObject(o, 2, 2, 0, 0);
    expect(s.text?.path?.[0]).toEqual([-1000, 0]);
    expect(s.text?.path?.[1]).toEqual([0, -400]);
  });
});

describe('one letter', () => {
  it('moves, sizes and turns only the chosen letter', async () => {
    const font = await loadFont('geist', diskFetch);
    const base = defaultTextSpec(0, 0, 'I I');
    const flat = geometryBounds(layoutText(font, base))!;
    // Letter 3 (the second I; the space is letter 2) raised 5 mm and twice the size.
    const moved = geometryBounds(layoutText(font, { ...base, letters: [null, null, { dy: -50, scale: 2 }] }))!;
    expect(moved.minY).toBeCloseTo(flat.minY - 100, -1);
    expect(moved.maxY).toBeCloseTo(flat.maxY, -1);
    // Turned 90°: the letter lies down, so the text gets wider and less tall.
    const turned = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'I'), letters: [{ rotate: 90 }] }))!;
    expect(turned.maxX - turned.minX).toBeGreaterThan(turned.maxY - turned.minY);
  });
});
