/**
 * Picture clean-up before tracing: crop, erase, merge two colours, or leave a colour out.
 * Every function returns a new picture and leaves the one it was given alone, so each step can
 * be undone. Erased and left-out parts become transparent, which the tracer leaves unsewn.
 */
import type { RasterImage, RGB } from './autoDigitize';

const copy = (img: RasterImage): RasterImage => ({ width: img.width, height: img.height, data: new Uint8ClampedArray(img.data) });

/** Keep only the rectangle between two corners (picture pixels, any order). */
export function cropRaster(img: RasterImage, x0: number, y0: number, x1: number, y1: number): RasterImage {
  const left = Math.max(0, Math.floor(Math.min(x0, x1)));
  const top = Math.max(0, Math.floor(Math.min(y0, y1)));
  const right = Math.min(img.width, Math.ceil(Math.max(x0, x1)));
  const bottom = Math.min(img.height, Math.ceil(Math.max(y0, y1)));
  const w = right - left;
  const h = bottom - top;
  if (w < 4 || h < 4) return img;
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) data.set(img.data.subarray(((top + y) * img.width + left) * 4, ((top + y) * img.width + right) * 4), y * w * 4);
  return { width: w, height: h, data };
}

/** Erase (make transparent) along a brush stroke of radius r, in place. */
export function eraseStrokeInPlace(img: RasterImage, pts: [number, number][], r: number): void {
  const R = Math.max(1, r);
  const dab = (cx: number, cy: number) => {
    for (let y = Math.max(0, Math.floor(cy - R)); y <= Math.min(img.height - 1, Math.ceil(cy + R)); y++)
      for (let x = Math.max(0, Math.floor(cx - R)); x <= Math.min(img.width - 1, Math.ceil(cx + R)); x++)
        if ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 <= R * R) img.data[(y * img.width + x) * 4 + 3] = 0;
  };
  if (pts.length === 1) dab(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) {
    const [ax, ay] = pts[i - 1];
    const [bx, by] = pts[i];
    const n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / (R * 0.5)));
    for (let k = 0; k <= n; k++) dab(ax + ((bx - ax) * k) / n, ay + ((by - ay) * k) / n);
  }
}

/** Erase along a stroke, returning a new picture. */
export function eraseStroke(img: RasterImage, pts: [number, number][], r: number): RasterImage {
  const out = copy(img);
  eraseStrokeInPlace(out, pts, r);
  return out;
}

/** Index of the palette colour closest to a pixel. */
export function nearestIndex(palette: RGB[], r: number, g: number, b: number): number {
  let best = 0;
  let bd = Infinity;
  palette.forEach((c, i) => {
    const d = (c[0] - r) ** 2 + (c[1] - g) ** 2 + (c[2] - b) ** 2;
    if (d < bd) {
      bd = d;
      best = i;
    }
  });
  return best;
}

/** Paint every pixel that belongs to palette colour `from` in colour `to`. */
export function mergeColor(img: RasterImage, palette: RGB[], from: number, to: number): RasterImage {
  const out = copy(img);
  const c = palette[to];
  for (let i = 0; i < out.data.length; i += 4) {
    if (out.data[i + 3] < 128) continue;
    if (nearestIndex(palette, out.data[i], out.data[i + 1], out.data[i + 2]) === from) {
      out.data[i] = c[0];
      out.data[i + 1] = c[1];
      out.data[i + 2] = c[2];
    }
  }
  return out;
}

/** Make every pixel of palette colour `idx` transparent, so it isn't sewn. */
export function dropColor(img: RasterImage, palette: RGB[], idx: number): RasterImage {
  const out = copy(img);
  for (let i = 0; i < out.data.length; i += 4) {
    if (out.data[i + 3] < 128) continue;
    if (nearestIndex(palette, out.data[i], out.data[i + 1], out.data[i + 2]) === idx) out.data[i + 3] = 0;
  }
  return out;
}

/** Where a pointer falls on a picture drawn with object-fit: contain in a box. */
export function pointToPixel(
  clientX: number,
  clientY: number,
  box: { left: number; top: number; width: number; height: number },
  img: { width: number; height: number },
): [number, number] {
  const s = Math.min(box.width / img.width, box.height / img.height);
  const ox = box.left + (box.width - img.width * s) / 2;
  const oy = box.top + (box.height - img.height * s) / 2;
  return [(clientX - ox) / s, (clientY - oy) / s];
}
