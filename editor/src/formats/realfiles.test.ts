import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { CMD } from '../model/types';
import { readStitchFile } from './index';

// Real files: logo.vp3 is a test file of our main site; logo.xxx is that design written by pyembroidery 1.5.1.
// pyembroidery reads both as 8,395 stitches, 3 threads (#c8102e, #1f3a5f, #ffffff), 90.0 × 50.0 mm.
const read = (name: string) => readStitchFile(name, new Uint8Array(readFileSync(resolve(__dirname, 'fixtures', name))));

describe.each(['logo.vp3', 'logo.xxx'])('reading %s', (name) => {
  const p = read(name);
  const stitches = p.cmds.filter((c) => c === CMD.STITCH).length;
  it('matches pyembroidery: stitch count, colours and size', () => {
    expect(Math.abs(stitches - 8395)).toBeLessThanOrEqual(3);
    expect(p.threads.map((t) => t.hex.toLowerCase())).toEqual(['#c8102e', '#1f3a5f', '#ffffff']);
    const xs: number[] = [], ys: number[] = [];
    p.cmds.forEach((c, i) => c === CMD.STITCH && (xs.push(p.xs[i]), ys.push(p.ys[i])));
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(900, -1);
    expect(Math.max(...ys) - Math.min(...ys)).toBeCloseTo(500, -1);
  });
});
