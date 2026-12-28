import { describe, expect, it } from 'vitest';
import type { RasterImage, RGB } from './autoDigitize';
import { cropRaster, dropColor, eraseStroke, mergeColor, nearestIndex, pointToPixel } from './cleanup';

/** Left half red, right half blue, 20 × 10. */
function twoColors(): RasterImage {
  const w = 20;
  const h = 10;
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) data.set(x < 10 ? [220, 20, 30, 255] : [20, 40, 200, 255], (y * w + x) * 4);
  return { width: w, height: h, data };
}
const px = (img: RasterImage, x: number, y: number) => Array.from(img.data.subarray((y * img.width + x) * 4, (y * img.width + x) * 4 + 4));
const palette: RGB[] = [
  [220, 20, 30],
  [20, 40, 200],
];

describe('picture clean-up', () => {
  it('crops to a rectangle, corners in any order', () => {
    const img = twoColors();
    const c = cropRaster(img, 15, 8, 5, 2);
    expect([c.width, c.height]).toEqual([10, 6]);
    expect(px(c, 0, 0)).toEqual(px(img, 5, 2));
    expect(px(c, 9, 5)).toEqual(px(img, 14, 7));
    // A tiny drag (a click) changes nothing.
    expect(cropRaster(img, 3, 3, 4, 4)).toBe(img);
  });

  it('erases along a stroke and leaves the original alone', () => {
    const img = twoColors();
    const e = eraseStroke(img, [[2, 5], [17, 5]], 1.5);
    expect(px(e, 10, 5)[3]).toBe(0);
    expect(px(e, 10, 0)[3]).toBe(255);
    expect(px(img, 10, 5)[3]).toBe(255);
  });

  it('merges one colour into another, or leaves it out', () => {
    const img = twoColors();
    const m = mergeColor(img, palette, 1, 0);
    expect(px(m, 15, 5)).toEqual([220, 20, 30, 255]);
    const d = dropColor(img, palette, 0);
    expect(px(d, 3, 5)[3]).toBe(0);
    expect(px(d, 15, 5)[3]).toBe(255);
    expect(nearestIndex(palette, 30, 30, 190)).toBe(1);
  });

  it('maps a pointer to picture pixels with the picture fitted into its box', () => {
    // 20 × 10 picture in a 200 × 200 box: scale 10, centred with 50 px bands above and below.
    expect(pointToPixel(100, 100, { left: 0, top: 0, width: 200, height: 200 }, { width: 20, height: 10 })).toEqual([10, 5]);
    expect(pointToPixel(0, 50, { left: 0, top: 0, width: 200, height: 200 }, { width: 20, height: 10 })).toEqual([0, 0]);
  });
});
