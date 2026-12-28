import { describe, expect, it } from 'vitest';
import { CMD } from '../model/types';
import type { RasterImage } from './autoDigitize';
import { adjustTone, crossings, flashPhoto, oneLinePath, oneLinePhoto, pathStitches } from './photoLine';

/** A dark disc fading out to white, with a white hole in the middle. */
function picture(n = 200): RasterImage {
  const data = new Uint8ClampedArray(n * n * 4);
  for (let y = 0; y < n; y++)
    for (let x = 0; x < n; x++) {
      const r = Math.hypot(x - n / 2, y - n / 2) / (n / 2);
      const v = r < 0.15 ? 255 : Math.min(255, Math.round(r * 260));
      data.set([v, v, v, 255], (y * n + x) * 4);
    }
  return { width: n, height: n, data };
}

describe('one-line photo', () => {
  const img = picture();
  const path = oneLinePath(img, 600, 14);

  it('is one line that never crosses itself', () => {
    expect(path.length).toBeGreaterThan(300);
    expect(crossings(path)).toEqual([]);
  });

  it('is denser where the picture is darker', () => {
    const near = path.filter(([x, y]) => Math.hypot(x, y) > 60 && Math.hypot(x, y) < 150).length;
    const far = path.filter(([x, y]) => Math.hypot(x, y) > 230 && Math.hypot(x, y) < 300).length;
    // Same-sized rings would hold similar counts if the density were even; the far ring is larger.
    const nearArea = Math.PI * (150 ** 2 - 60 ** 2);
    const farArea = Math.PI * (300 ** 2 - 230 ** 2);
    expect(near / nearArea).toBeGreaterThan((far / farArea) * 2);
  });

  it('is the same every time', () => {
    expect(oneLinePath(img, 600, 14)).toEqual(path);
  });

  it('sews in stitches of at most 3.5 mm, starting with a jump', () => {
    const s = pathStitches(path);
    expect(s[2]).toBe(CMD.JUMP);
    for (let i = 3; i + 5 < s.length; i += 3) {
      expect(s[i + 5]).toBe(CMD.STITCH);
      expect(Math.hypot(s[i + 3] - s[i], s[i + 4] - s[i + 1])).toBeLessThanOrEqual(36.5);
    }
  });

  it('makes one raw-stitch object in the chosen thread', () => {
    const res = oneLinePhoto(img, { size: 600, spacing: 14, hex: '#1A1A1A', threads: [] });
    expect(res.objects).toHaveLength(1);
    expect(res.objects[0].type).toBe('stitches');
    expect(res.threads.some((t) => t.hex.toUpperCase() === '#1A1A1A')).toBe(true);
    expect(res.preview.length).toBe(200 * 200 * 4);
  });
});

describe('photo flash', () => {
  const img = picture();
  it('shades only inside the oval and adds a satin frame in the second color', () => {
    const res = flashPhoto(img, { size: 600, rowGap: 12, hex: '#1A1A1A', shape: 'oval', frame: true, frameHex: '#B8862F', threads: [] });
    expect(res.objects.map((o) => o.type)).toEqual(['stitches', 'satin']);
    const g = res.objects[0].geometry;
    if (g.kind !== 'stitches') throw new Error('expected stitches');
    // Rows sit inside the oval (shrunk by the frame), allowing for the zigzag.
    for (let i = 0; i < g.data.length; i += 3) {
      if (g.data[i + 2] !== CMD.STITCH) continue;
      expect(Math.hypot(g.data[i], g.data[i + 1])).toBeLessThan(300 - 40 + 8);
    }
    expect(res.threads).toHaveLength(2);
  });
  it('without a frame it is one object', () => {
    const res = flashPhoto(img, { size: 600, rowGap: 12, hex: '#1A1A1A', shape: 'rect', frame: false, frameHex: '#B8862F', threads: [] });
    expect(res.objects).toHaveLength(1);
  });
});

describe('brightness and contrast', () => {
  it('brightens and leaves the original alone', () => {
    const img = picture(20);
    const out = adjustTone(img, 30, 0);
    expect(out.data[(10 * 20 + 2) * 4]).toBeGreaterThan(img.data[(10 * 20 + 2) * 4]);
    expect(adjustTone(img, 0, 0)).toBe(img);
  });
});
