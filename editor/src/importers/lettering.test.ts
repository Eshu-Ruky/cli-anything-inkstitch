import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import { areasOf, geometryBounds } from '../engine/geom';
import { areaOfAreas } from '../engine/clip';
import sample from '../model/harbor-club-badge.tatami.json';
import { rotateObject, scaleObject } from '../model/transform';
import type { Project } from '../model/types';
import { bend, defaultTextSpec, warpPoint, LETTERING_FONTS, layoutText, lineStep, loadFont, makeTextObject, textObjectName } from './lettering';

const diskFetch = async (url: string) => {
  const file = url.split('/').pop()!;
  const buf = readFileSync(resolve(__dirname, '../../public/lettering', file));
  return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) as ArrayBuffer;
};

describe('lettering', () => {
  it('sets a font whose ligature rules the reader does not know letter by letter', async () => {
    const font = await loadFont('geist', diskFetch);
    const spec = defaultTextSpec(0, 0, 'RUKY');
    const usual = layoutText(font, spec);
    const odd = Object.assign(Object.create(font), { stringToGlyphs: () => { throw new Error('substFormat: 2 is not yet supported'); } });
    expect(layoutText(odd, spec)).toEqual(usual);
  });

  it('lays out several lines below the first, as far apart as the line spacing', async () => {
    const font = await loadFont('geist', diskFetch);
    const one = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'HELLO'), height: 100 }))!;
    const spec = { ...defaultTextSpec(0, 0, 'HELLO\nHI'), height: 100 };
    const two = geometryBounds(layoutText(font, spec))!;
    // The first line stays where it was; the second sits one line step lower.
    expect(Math.abs(two.minY - one.minY)).toBeLessThanOrEqual(2);
    expect(Math.abs(two.maxY - lineStep(spec))).toBeLessThanOrEqual(5);
    const wider = geometryBounds(layoutText(font, { ...spec, lineSpacing: 300 }))!;
    expect(Math.abs(wider.maxY - 300)).toBeLessThanOrEqual(5);
    // Both lines centered by default.
    expect(Math.abs(two.minX + two.maxX)).toBeLessThan(10);
    expect(textObjectName('HELLO\nHI')).toBe('“HELLO HI”');
  });

  it('aligns the lines left or right within the block', async () => {
    const font = await loadFont('geist', diskFetch);
    const base = { ...defaultTextSpec(0, 0, 'WIDE LINE\nI'), height: 100 };
    const secondLine = (align: 'left' | 'right') => {
      const g = layoutText(font, { ...base, align });
      if (g.kind !== 'compound') throw new Error('compound');
      // The "I" is the only part below the first line.
      const low = g.parts.filter((p) => p.points.every(([, y]) => y > 50));
      return geometryBounds({ kind: 'compound', parts: low })!;
    };
    const block = geometryBounds(layoutText(font, base))!;
    expect(secondLine('left').minX - block.minX).toBeLessThan(20);
    expect(block.maxX - secondLine('right').maxX).toBeLessThan(20);
  });

  it('puts text around a circle on one line', async () => {
    const font = await loadFont('geist', diskFetch);
    const a = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'AB\nCD'), shape: 'circle' }))!;
    const b = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'AB CD'), shape: 'circle' }))!;
    expect(a).toEqual(b);
  });

  it('stays editable text when turned, and its outlines match a fresh layout', async () => {
    const font = await loadFont('geist', diskFetch);
    const spec = { ...defaultTextSpec(120, -40, 'TURN'), height: 100 };
    const o = { ...makeTextObject(spec, layoutText(font, spec), 't1'), entry: [0, 0] as [number, number] };
    const turned = rotateObject(o, 30, 0, 0);
    expect(turned.text?.rotation).toBe(30);
    expect(turned.entry).toEqual([0, 0]);
    // The baseline center turned 30° counter-clockwise about the origin (y down).
    expect(turned.text!.x).toBe(Math.round(120 * Math.cos(Math.PI / 6) - 40 * Math.sin(Math.PI / 6)));
    expect(turned.text!.y).toBe(Math.round(-120 * Math.sin(Math.PI / 6) - 40 * Math.cos(Math.PI / 6)));
    const again = layoutText(font, turned.text!);
    const a = geometryBounds(turned.geometry)!;
    const b = geometryBounds(again)!;
    for (const k of ['minX', 'minY', 'maxX', 'maxY'] as const) expect(Math.abs(a[k] - b[k])).toBeLessThanOrEqual(2);
    // Turning back to level drops the turn.
    expect(rotateObject(turned, -30, 0, 0).text?.rotation).toBeUndefined();
  });

  it('keeps lettering as text when resized evenly, and as outlines when stretched', async () => {
    const font = await loadFont('geist', diskFetch);
    const spec = defaultTextSpec(0, 0, 'AB');
    const o = makeTextObject(spec, layoutText(font, spec), 't1');
    expect(scaleObject(o, 2, 2, 0, 0).text?.height).toBe(200);
    const stretched = scaleObject(o, 2, 1, 0, 0);
    expect(stretched.text).toBeUndefined();
    expect(stretched.geometry.kind).toBe('compound');
  });

  it('loads every bundled font', async () => {
    for (const f of LETTERING_FONTS) {
      const font = await loadFont(f.id, diskFetch);
      expect(font.unitsPerEm).toBeGreaterThan(0);
    }
  });

  it('lays out text at the requested cap height, centered on x', async () => {
    const font = await loadFont('geist', diskFetch);
    const g = layoutText(font, { ...defaultTextSpec(0, 0, 'HELLO'), height: 100 });
    const b = geometryBounds(g)!;
    expect(b.maxY - b.minY).toBeGreaterThan(95);
    expect(b.maxY - b.minY).toBeLessThan(105);
    expect(Math.abs(b.minX + b.maxX)).toBeLessThan(10);
    expect(b.maxY).toBeLessThanOrEqual(5); // sits on the baseline (round overshoot allowed)
  });

  it('wraps text around a whole circle', async () => {
    const font = await loadFont('geist', diskFetch);
    const g = layoutText(font, { ...defaultTextSpec(0, 0, 'AROUND THE WORLD · '), height: 60, shape: 'circle' });
    const b = geometryBounds(g)!;
    // Roughly as wide as tall, and the text reaches all the way round (below its start).
    expect((b.maxX - b.minX) / (b.maxY - b.minY)).toBeGreaterThan(0.8);
    expect((b.maxX - b.minX) / (b.maxY - b.minY)).toBeLessThan(1.25);
    expect(b.maxY).toBeGreaterThan(300);
  });

  it('winds text inward on a spiral', async () => {
    const font = await loadFont('geist', diskFetch);
    const spec = { ...defaultTextSpec(0, 0, 'A LONG SPIRAL OF LETTERS GOING ROUND AND ROUND'), height: 50, arc: 400, shape: 'spiral' as const };
    const b = geometryBounds(layoutText(font, spec))!;
    // Inside the start circle (diameter 80 mm), but going round more than once.
    expect(b.maxX - b.minX).toBeLessThan(900);
    expect(b.maxY).toBeGreaterThan(500);
  });

  it('warps the letter envelope', async () => {
    expect(warpPoint([0, -100], 0.5, 100, 'arch', 50)).toEqual([0, -150]);
    expect(warpPoint([0, 0], 0.5, 100, 'arch', 50)).toEqual([0, 0]);
    expect(warpPoint([0, 0], 0.5, 100, 'bulge', 50)[1]).toBeCloseTo(25);
    expect(warpPoint([0, -100], 0, 100, 'arch', 50)).toEqual([0, -100]);
    const font = await loadFont('geist', diskFetch);
    const flat = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'WARP'), height: 100 }))!;
    const arched = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'WARP'), height: 100, warp: 'arch', warpAmount: 50 }))!;
    expect(flat.maxY - flat.minY).toBeLessThan(110);
    expect(arched.maxY - arched.minY).toBeGreaterThan(130);
    expect(arched.maxX - arched.minX).toBeCloseTo(flat.maxX - flat.minX, -1);
  });

  it('keeps counters as holes (O has a hole)', async () => {
    const font = await loadFont('geist', diskFetch);
    const g = layoutText(font, defaultTextSpec(0, 0, 'O'));
    expect(g.kind).toBe('compound');
    if (g.kind === 'compound') expect(g.parts[0].holes?.length).toBe(1);
  });

  it('makes letters thicker or thinner with any font, keeping their holes', async () => {
    for (const id of ['geist', 'pacifico']) {
      const font = await loadFont(id, diskFetch);
      const base = { ...defaultTextSpec(0, 0, 'BOLD'), font: id, height: 120 };
      const inked = (thickness?: number) => areaOfAreas(areasOf(layoutText(font, { ...base, thickness })));
      const normal = inked();
      expect(inked(8)).toBeGreaterThan(normal * 1.1);
      expect(inked(-4)).toBeLessThan(normal * 0.95);
      expect(inked(0)).toBe(normal);
    }
    // Thicker letters still keep the counter of O open at a sensible thickness.
    const font = await loadFont('geist', diskFetch);
    const g = layoutText(font, { ...defaultTextSpec(0, 0, 'O'), height: 120, thickness: 6 });
    if (g.kind !== 'compound') throw new Error('compound');
    expect(g.parts[0]?.holes?.length).toBe(1);
    // The layout grows by half the thickness on each side.
    const plain = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'I'), height: 120 }))!;
    const thick = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'I'), height: 120, thickness: 10 }))!;
    expect(Math.abs(plain.minY - thick.minY - 5)).toBeLessThanOrEqual(1);
  });

  it('adds letter spacing', async () => {
    const font = await loadFont('oswald', diskFetch);
    const narrow = geometryBounds(layoutText(font, defaultTextSpec(0, 0, 'ABC')))!;
    const wide = geometryBounds(layoutText(font, { ...defaultTextSpec(0, 0, 'ABC'), spacing: 50 }))!;
    expect(wide.maxX - wide.minX).toBeCloseTo(narrow.maxX - narrow.minX + 100, -1);
  });

  it('bends text over an arc', () => {
    expect(bend([0, 0], 500)).toEqual([0, 0]);
    const [, y] = bend([200, 0], 500);
    expect(y).toBeGreaterThan(0); // ends drop for an upward arc
    const [, y2] = bend([200, 0], -500);
    expect(y2).toBeLessThan(0);
  });

  it('produces sewable satin lettering', async () => {
    const font = await loadFont('roboto-slab', diskFetch);
    const spec = defaultTextSpec(0, 0, 'Abc');
    const obj = makeTextObject(spec, layoutText(font, spec), 't1');
    const plan = generatePlan({ ...(sample as unknown as Project), objects: [obj] });
    expect(plan.stitchCount).toBeGreaterThan(200);
    expect(obj.name).toBe('“Abc”');
  });

  it('returns an empty geometry for blank text', async () => {
    const font = await loadFont('pacifico', diskFetch);
    expect(layoutText(font, defaultTextSpec(0, 0, '   '))).toEqual({ kind: 'compound', parts: [] });
  });
});
