import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { beforeEach, describe, expect, it } from 'vitest';
import { areasOf, geometryBounds } from '../engine/geom';
import { generatePlan } from '../engine/plan';
import { defaultTextSpec, layoutText, loadFont } from '../importers/lettering';
import { envelopeObject, fillHoles, hasHoles, slantObject } from './envelope';
import sample from './harbor-club-badge.tatami.json';
import { asCopied, deleteStyle, loadStyles, saveStyle } from './savedStyles';
import { pasteStyle } from './style';
import type { Project, StitchObject } from './types';

const diskFetch = async (url: string) => {
  const buf = readFileSync(resolve(__dirname, '../../public/lettering', url.split('/').pop()!));
  return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) as ArrayBuffer;
};

const box = (holes = false): StitchObject => ({
  id: 'b',
  name: 'Box',
  type: 'tatami',
  thread: 't1',
  visible: true,
  locked: false,
  geometry: {
    kind: 'polygon',
    points: [[0, 0], [400, 0], [400, 200], [0, 200]],
    holes: holes ? [[[150, 50], [250, 50], [250, 150], [150, 150]]] : undefined,
  },
  params: {},
  advanced: {},
});

describe('slant, envelope and holes for any shape', () => {
  it('slant leans the top sideways and keeps the bottom edge in place', () => {
    const s = slantObject(box(), 45);
    const pts = s.geometry.kind === 'polygon' ? s.geometry.points : [];
    // bottom (y = 200) stays, top (y = 0) moves right by its height
    expect(pts).toEqual([[200, 0], [600, 0], [400, 200], [0, 200]]);
  });

  it('an arch envelope lifts the middle of the top and leaves the bottom', () => {
    const e = envelopeObject(box(), 'arch', 50);
    const b = geometryBounds(e.geometry)!;
    expect(b.maxY).toBe(200);
    expect(b.minY).toBeLessThan(-80); // the top bulged up by about half the height
    expect(e.geometry.kind === 'polygon' && e.geometry.points.length).toBeGreaterThan(20);
    // still a sewable shape
    expect(areasOf(e.geometry)).toHaveLength(1);
  });

  it('fills in holes', () => {
    const o = box(true);
    expect(hasHoles(o.geometry)).toBe(true);
    const f = fillHoles(o);
    expect(hasHoles(f.geometry)).toBe(false);
    expect(areasOf(f.geometry)[0].holes).toHaveLength(0);
  });
});

describe('lettering: slant, vertical letters and new shapes', () => {
  it('slant leans the letters; vertical stacks them', async () => {
    const font = await loadFont('geist', diskFetch);
    const spec = { ...defaultTextSpec(0, 0, 'II'), height: 100 };
    const plain = geometryBounds(layoutText(font, spec))!;
    const leaned = geometryBounds(layoutText(font, { ...spec, slant: 20 }))!;
    // The tops move right by height × tan 20° ≈ 36.
    expect(leaned.maxX - plain.maxX).toBeGreaterThan(25);
    expect(Math.abs(leaned.minX - plain.minX)).toBeLessThan(5);
    const tall = geometryBounds(layoutText(font, { ...spec, content: 'ABC', vertical: true }))!;
    expect(tall.maxY - tall.minY).toBeGreaterThan(250);
    expect(tall.maxX - tall.minX).toBeLessThan(120);
  });
});

describe('saved styles', () => {
  beforeEach(() => localStorage.clear());
  it('saves by name, replaces a same-named one, and applies like pasted settings', () => {
    saveStyle({ name: 'Cap satin', type: 'satin', params: { density: 3, width: 40 }, advanced: { underlay: 'none' } });
    saveStyle({ name: 'cap satin', type: 'satin', params: { density: 4 }, advanced: {} });
    saveStyle({ name: 'Airy fill', type: 'tatami', params: { rowSpacing: 6 }, advanced: {} });
    const list = loadStyles();
    expect(list.map((x) => x.name)).toEqual(['Airy fill', 'cap satin']);
    const o = pasteStyle(box(), asCopied(list[0]));
    expect(o.params.rowSpacing).toBe(6);
    expect(deleteStyle('Airy fill').map((x) => x.name)).toEqual(['cap satin']);
  });
});

describe('trim distance', () => {
  it('a longer trim distance cuts the thread less often', () => {
    const p = structuredClone(sample) as Project;
    const trims = (t?: number) => generatePlan({ ...p, trimAbove: t }).trims;
    expect(trims(200)).toBeLessThanOrEqual(trims());
  });
});
