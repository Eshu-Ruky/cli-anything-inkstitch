/**
 * Two more ways to sew a photo:
 *
 * - One line (like Hatch's Reef PhotoStitch): the photo becomes a single continuous running line
 *   that never crosses itself. Points are placed more thickly where the photo is darker (error
 *   diffusion), joined in Hilbert-curve order, shortened by 2-opt, and any crossing left is undone.
 * - Flash (like Hatch's Photo Flash): one-thread shading rows cut to a rectangle, oval or circle,
 *   with a satin frame in a second colour.
 *
 * World units are 0.1 mm, the picture is centred on the origin, y points down.
 */
import { CMD, type StitchObject, type Thread } from '../model/types';
import { colorName, ensureThread, newId } from '../model/project';
import type { Pt } from '../model/types';
import type { RasterImage, RGB } from './autoDigitize';

export type FlashShape = 'rect' | 'oval' | 'circle';

const lum = (r: number, g: number, b: number) => 0.299 * r + 0.587 * g + 0.114 * b;
const FABRIC: RGB = [232, 226, 214];

/** Brightness and contrast (each -50…50), applied to a copy of the picture. */
export function adjustTone(img: RasterImage, brightness: number, contrast: number): RasterImage {
  if (!brightness && !contrast) return img;
  const k = (1 + contrast / 100) / (1 - contrast / 100); // 1 at 0, 3 at +50, 1/3 at -50
  const add = brightness * 2.2;
  const out = new Uint8ClampedArray(img.data.length);
  for (let i = 0; i < img.data.length; i += 4) {
    for (let c = 0; c < 3; c++) out[i + c] = (img.data[i + c] - 128) * k + 128 + add;
    out[i + 3] = img.data[i + 3];
  }
  return { width: img.width, height: img.height, data: out };
}

/** Seeded random numbers, so the same photo gives the same design. */
function rng(seed: number) {
  let s = seed >>> 0 || 1;
  return () => {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    return (s >>> 0) / 4294967296;
  };
}

interface Frame {
  scale: number;
  hw: number;
  hh: number;
  /** Darkness 0–1 at a world point, or -1 outside the picture / where it is transparent. */
  dark(x: number, y: number): number;
}

/** The photo's own light and dark ends (2nd and 98th percentile), so flat photos still shade. */
function levels(img: RasterImage): [number, number] {
  const hist = new Uint32Array(256);
  let n = 0;
  for (let i = 0; i < img.data.length; i += 16) {
    if (img.data[i + 3] < 128) continue;
    hist[Math.round(lum(img.data[i], img.data[i + 1], img.data[i + 2]))]++;
    n++;
  }
  if (!n) return [0, 255];
  const at = (q: number) => {
    let acc = 0;
    for (let v = 0; v < 256; v++) if ((acc += hist[v]) >= q * n) return v;
    return 255;
  };
  const lo = at(0.02);
  const hi = at(0.98);
  return hi - lo < 40 ? [Math.max(0, (lo + hi) / 2 - 20), Math.min(255, (lo + hi) / 2 + 20)] : [lo, hi];
}

function frameOf(img: RasterImage, size: number): Frame {
  const { width: w, height: h, data } = img;
  const scale = size / Math.max(w, h);
  const [lo, hi] = levels(img);
  return {
    scale,
    hw: (w * scale) / 2,
    hh: (h * scale) / 2,
    dark(x, y) {
      const px = Math.floor(x / scale + w / 2);
      const py = Math.floor(y / scale + h / 2);
      if (px < 0 || py < 0 || px >= w || py >= h) return -1;
      const k = (py * w + px) * 4;
      if (data[k + 3] < 128) return -1;
      return Math.max(0, Math.min(1, (hi - lum(data[k], data[k + 1], data[k + 2])) / (hi - lo)));
    },
  };
}

/* ---------- One line ---------- */

/** A few points even in white areas, so the line wanders there instead of crossing in long hops. */
const LIGHT_FLOOR = 0.035;

/** Box blur of a grid, ignoring cells marked -1. */
function boxBlur(src: Float32Array, nx: number, ny: number, r: number): Float32Array {
  const pass = (a: Float32Array, horiz: boolean) => {
    const out = new Float32Array(a.length);
    const n1 = horiz ? ny : nx;
    const n2 = horiz ? nx : ny;
    for (let u = 0; u < n1; u++) {
      let sum = 0;
      let cnt = 0;
      const at = (v: number) => (horiz ? u * nx + v : v * nx + u);
      for (let v = 0; v < Math.min(r, n2); v++) if (a[at(v)] >= 0) (sum += a[at(v)]), cnt++;
      for (let v = 0; v < n2; v++) {
        const add = v + r;
        const sub = v - r - 1;
        if (add < n2 && a[at(add)] >= 0) (sum += a[at(add)]), cnt++;
        if (sub >= 0 && a[at(sub)] >= 0) (sum -= a[at(sub)]), cnt--;
        out[at(v)] = cnt ? sum / cnt : 0;
      }
    }
    return out;
  };
  return pass(pass(src, true), false);
}

/**
 * Points scattered by darkness: at most one per cell of `cell` units. Error diffusion
 * (Floyd–Steinberg) decides which cells get one, which keeps detail far better than chance;
 * a small jitter then hides the grid.
 */
export function scatter(f: Frame, cell: number, seed = 7): Pt[] {
  const r = rng(seed);
  const pts: Pt[] = [];
  const nx = Math.ceil((2 * f.hw) / cell);
  const ny = Math.ceil((2 * f.hh) / cell);
  const want = new Float32Array(nx * ny);
  for (let j = 0; j < ny; j++)
    for (let i = 0; i < nx; i++) {
      // Average a few samples per cell.
      let sum = 0;
      let cnt = 0;
      for (const [ox, oy] of [[0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]]) {
        const d = f.dark(-f.hw + (i + ox) * cell, -f.hh + (j + oy) * cell);
        if (d >= 0) {
          sum += d;
          cnt++;
        }
      }
      want[j * nx + i] = cnt ? sum / cnt : -1;
    }
  // Local contrast: lift features (eyes, edges) above their surroundings, as an engraver would.
  const blur = boxBlur(want, nx, ny, Math.max(2, Math.round(60 / cell)));
  for (let k = 0; k < want.length; k++) if (want[k] >= 0) want[k] = LIGHT_FLOOR + (1 - LIGHT_FLOOR) * Math.max(0, Math.min(1, want[k] + 0.9 * (want[k] - blur[k]))) ** 1.5;
  for (let j = 0; j < ny; j++) {
    const ltr = j % 2 === 0;
    for (let s = 0; s < nx; s++) {
      const i = ltr ? s : nx - 1 - s;
      const k = j * nx + i;
      const v = want[k];
      if (v < 0) continue;
      const on = v >= 0.5;
      if (on) pts.push([-f.hw + (i + 0.3 + 0.4 * r()) * cell, -f.hh + (j + 0.3 + 0.4 * r()) * cell]);
      const e = v - (on ? 1 : 0);
      const dir = ltr ? 1 : -1;
      const add = (di: number, dj: number, w: number) => {
        const ii = i + di;
        const jj = j + dj;
        if (ii < 0 || ii >= nx || jj >= ny) return;
        const kk = jj * nx + ii;
        if (want[kk] >= 0) want[kk] += e * w;
      };
      add(dir, 0, 7 / 16);
      add(-dir, 1, 3 / 16);
      add(0, 1, 5 / 16);
      add(dir, 1, 1 / 16);
    }
  }
  return pts;
}

/** Grid of point indices for neighbour lookups. */
function grid(pts: Pt[], cell: number) {
  const cells = new Map<number, number[]>();
  const key = (gx: number, gy: number) => gx * 73856093 + gy;
  pts.forEach((p, i) => {
    const k = key(Math.floor(p[0] / cell), Math.floor(p[1] / cell));
    const list = cells.get(k);
    if (list) list.push(i);
    else cells.set(k, [i]);
  });
  return {
    near(p: Pt, ring: number, out: number[]) {
      out.length = 0;
      const gx = Math.floor(p[0] / cell);
      const gy = Math.floor(p[1] / cell);
      for (let dy = -ring; dy <= ring; dy++)
        for (let dx = -ring; dx <= ring; dx++) {
          const l = cells.get(key(gx + dx, gy + dy));
          if (l) out.push(...l);
        }
      return out;
    },
  };
}

const d2 = (a: Pt, b: Pt) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2;
const dist = (a: Pt, b: Pt) => Math.sqrt(d2(a, b));

/** Hilbert-curve index of a point on a 2^order grid (for a tour with no long jumps). */
function hilbert(x: number, y: number, order: number): number {
  let d = 0;
  for (let s = 1 << (order - 1); s > 0; s >>= 1) {
    const rx = (x & s) > 0 ? 1 : 0;
    const ry = (y & s) > 0 ? 1 : 0;
    d += s * s * ((3 * rx) ^ ry);
    if (ry === 0) {
      if (rx === 1) {
        x = s - 1 - x;
        y = s - 1 - y;
      }
      const t = x;
      x = y;
      y = t;
    }
  }
  return d;
}

/** Points in Hilbert-curve order: neighbours stay together, so the first tour has no long jumps. */
function hilbertTour(pts: Pt[]): number[] {
  let minX = Infinity;
  let minY = Infinity;
  let span = 1;
  for (const [x, y] of pts) (minX = Math.min(minX, x)), (minY = Math.min(minY, y));
  for (const [x, y] of pts) span = Math.max(span, x - minX, y - minY);
  const order = 10;
  const n = (1 << order) - 1;
  const keys = pts.map(([x, y]) => hilbert(Math.round(((x - minX) / span) * n), Math.round(((y - minY) / span) * n), order));
  return pts.map((_, i) => i).sort((a, b) => keys[a] - keys[b]);
}

/** Reverse tour[i..j] (inclusive) and keep pos in step. */
function reverse(tour: number[], pos: Int32Array, i: number, j: number) {
  while (i < j) {
    const a = tour[i];
    const b = tour[j];
    tour[i] = b;
    tour[j] = a;
    pos[b] = i;
    pos[a] = j;
    i++;
    j--;
  }
}

/** 2-opt on an open path with neighbour lists: shortens it and undoes most crossings. */
function twoOpt(pts: Pt[], tour: number[], cell: number, budgetMs = 2500) {
  const n = tour.length;
  if (n < 4) return;
  const pos = new Int32Array(n);
  tour.forEach((p, i) => (pos[p] = i));
  const g = grid(pts, cell);
  const buf: number[] = [];
  const neigh: Int32Array[] = pts.map((p, i) => {
    const near = g.near(p, 2, buf).filter((j) => j !== i);
    near.sort((a, b) => d2(p, pts[a]) - d2(p, pts[b]));
    return Int32Array.from(near.slice(0, 10));
  });
  const t0 = Date.now();
  let improved = true;
  while (improved && Date.now() - t0 < budgetMs) {
    improved = false;
    for (let i = 0; i < n - 1; i++) {
      const a = tour[i];
      const b = tour[i + 1];
      const dab = dist(pts[a], pts[b]);
      for (const c of neigh[a]) {
        const dac = dist(pts[a], pts[c]);
        if (dac >= dab) break;
        const j = pos[c];
        // Edges (a,b) and (c,d): replace with (a,c) and (b,d).
        if (j > i + 1) {
          const d = j + 1 < n ? tour[j + 1] : -1;
          const old = dab + (d >= 0 ? dist(pts[c], pts[d]) : 0);
          const nw = dac + (d >= 0 ? dist(pts[b], pts[d]) : 0);
          if (nw < old - 0.01) {
            reverse(tour, pos, i + 1, j);
            improved = true;
            break;
          }
        } else if (j < i) {
          // c comes first: edges (p,c) and (a,b) -> (p,a) and (c,b), reversing c..a.
          const p = j > 0 ? tour[j - 1] : -1;
          const old = dab + (p >= 0 ? dist(pts[p], pts[c]) : 0);
          const nw = dist(pts[c], pts[b]) + (p >= 0 ? dist(pts[p], pts[a]) : 0);
          if (nw < old - 0.01) {
            reverse(tour, pos, j, i);
            improved = true;
            break;
          }
        }
      }
    }
  }
}

function segCross(a: Pt, b: Pt, c: Pt, d: Pt): boolean {
  const o = (p: Pt, q: Pt, r: Pt) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  const o1 = o(a, b, c);
  const o2 = o(a, b, d);
  const o3 = o(c, d, a);
  const o4 = o(c, d, b);
  return o1 * o2 < 0 && o3 * o4 < 0;
}

/** Pairs of path segments that cross (segment k joins path[k] and path[k+1]). */
export function crossings(path: Pt[], limit = Infinity): [number, number][] {
  const out: [number, number][] = [];
  const cell = 40;
  const cells = new Map<number, number[]>();
  const key = (gx: number, gy: number) => gx * 73856093 + gy;
  for (let k = 0; k < path.length - 1; k++) {
    const a = path[k];
    const b = path[k + 1];
    const x0 = Math.floor(Math.min(a[0], b[0]) / cell);
    const x1 = Math.floor(Math.max(a[0], b[0]) / cell);
    const y0 = Math.floor(Math.min(a[1], b[1]) / cell);
    const y1 = Math.floor(Math.max(a[1], b[1]) / cell);
    const seen = new Set<number>();
    for (let gx = x0; gx <= x1; gx++)
      for (let gy = y0; gy <= y1; gy++) {
        const l = cells.get(key(gx, gy));
        if (l) {
          for (const m of l) {
            if (m >= k - 1 || seen.has(m)) continue;
            seen.add(m);
            if (segCross(path[m], path[m + 1], a, b)) {
              out.push([m, k]);
              if (out.length >= limit) return out;
            }
          }
          l.push(k);
        } else cells.set(key(gx, gy), [k]);
      }
  }
  return out;
}

/** Undo any crossings left: each one is fixed by reversing the stretch between them. */
function uncross(pts: Pt[], tour: number[]) {
  const pos = new Int32Array(tour.length);
  for (let pass = 0; pass < 60; pass++) {
    const path = tour.map((i) => pts[i]);
    const xs = crossings(path, 400);
    if (!xs.length) return;
    tour.forEach((p, i) => (pos[p] = i));
    // Fix non-overlapping ones this pass (indices shift inside a reversed stretch).
    let lastEnd = -1;
    for (const [m, k] of xs.sort((a, b) => a[0] - b[0])) {
      if (m <= lastEnd) continue;
      if (!segCross(pts[tour[m]], pts[tour[m + 1]], pts[tour[k]], pts[tour[k + 1]])) continue;
      reverse(tour, pos, m + 1, k);
      lastEnd = k;
    }
  }
}

/** The one-line path for a picture, as world points. */
export function oneLinePath(img: RasterImage, size: number, spacing: number): Pt[] {
  const f = frameOf(img, size);
  const pts = scatter(f, spacing);
  if (pts.length < 2) return pts;
  const tour = hilbertTour(pts);
  twoOpt(pts, tour, spacing * 2);
  uncross(pts, tour);
  return tour.map((i) => [Math.round(pts[i][0]), Math.round(pts[i][1])] as Pt);
}

/** Stitches along a path: long hops split (max `maxLen`), tiny ones merged. */
export function pathStitches(path: Pt[], maxLen = 35, minLen = 4): number[] {
  if (!path.length) return [];
  const out: number[] = [path[0][0], path[0][1], CMD.JUMP];
  let last = path[0];
  for (let i = 1; i < path.length; i++) {
    const p = path[i];
    const L = dist(last, p);
    if (L < minLen && i < path.length - 1) continue;
    const n = Math.max(1, Math.ceil(L / maxLen));
    for (let k = 1; k <= n; k++) out.push(Math.round(last[0] + ((p[0] - last[0]) * k) / n), Math.round(last[1] + ((p[1] - last[1]) * k) / n), CMD.STITCH);
    last = p;
  }
  return out;
}

/** Draw a polyline onto an RGBA preview (picture pixel space). */
function drawLine(buf: Uint8ClampedArray, w: number, h: number, pts: Pt[], rgb: RGB, radius: number) {
  const r = Math.max(0.5, radius);
  const R = Math.ceil(r);
  const dot = (cx: number, cy: number) => {
    for (let y = Math.floor(cy - R); y <= cy + R; y++)
      for (let x = Math.floor(cx - R); x <= cx + R; x++) {
        if (x < 0 || y < 0 || x >= w || y >= h) continue;
        const a = Math.max(0, Math.min(1, r + 0.5 - Math.hypot(x + 0.5 - cx, y + 0.5 - cy)));
        if (a <= 0) continue;
        const k = (y * w + x) * 4;
        for (let c = 0; c < 3; c++) buf[k + c] = buf[k + c] * (1 - a) + rgb[c] * a;
      }
  };
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1];
    const [x1, y1] = pts[i];
    const n = Math.max(1, Math.ceil(Math.hypot(x1 - x0, y1 - y0) / Math.max(0.5, r * 0.8)));
    for (let k = 0; k <= n; k++) dot(x0 + ((x1 - x0) * k) / n, y0 + ((y1 - y0) * k) / n);
  }
}

function fabricPreview(img: RasterImage, inside?: (px: number, py: number) => boolean): Uint8ClampedArray {
  const { width: w, height: h, data } = img;
  const out = new Uint8ClampedArray(w * h * 4);
  for (let py = 0; py < h; py++)
    for (let px = 0; px < w; px++) {
      const k = (py * w + px) * 4;
      const off = data[k + 3] < 128 || (inside && !inside(px, py));
      out.set(off ? [44, 44, 44, 255] : [...FABRIC, 255], k);
    }
  return out;
}

const hexRgb = (hex: string): RGB => [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];

function stitchesObject(name: string, data: number[], thread: string): StitchObject {
  return { id: newId('o'), name, type: 'stitches', thread, visible: true, locked: false, geometry: { kind: 'stitches', data }, params: {}, advanced: {} };
}

export function oneLinePhoto(
  img: RasterImage,
  o: { size: number; spacing: number; hex: string; threads: Thread[] },
): { objects: StitchObject[]; threads: Thread[]; preview: Uint8ClampedArray } {
  const spacing = Math.max(8, o.spacing);
  const path = oneLinePath(img, o.size, spacing);
  const res = ensureThread(o.threads, o.hex);
  const objects = path.length > 1 ? [stitchesObject(`Photo line · ${colorName(o.hex)}`, pathStitches(path), res.id)] : [];
  const preview = fabricPreview(img);
  const scale = o.size / Math.max(img.width, img.height);
  const px = path.map(([x, y]) => [x / scale + img.width / 2, y / scale + img.height / 2] as Pt);
  drawLine(preview, img.width, img.height, px, hexRgb(o.hex), 2.4 / scale);
  return { objects, threads: res.threads, preview };
}

/* ---------- Flash ---------- */

/** Is a world point inside the flash shape (fitted to the picture)? */
export function flashInside(shape: FlashShape, hw: number, hh: number): (x: number, y: number) => boolean {
  if (shape === 'rect') return (x, y) => Math.abs(x) <= hw && Math.abs(y) <= hh;
  if (shape === 'oval') return (x, y) => (x / hw) ** 2 + (y / hh) ** 2 <= 1;
  const r = Math.min(hw, hh);
  return (x, y) => x * x + y * y <= r * r;
}

/** Closed centre line of the frame around the shape, `gap` outside it. */
export function flashFrameLine(shape: FlashShape, hw: number, hh: number, gap: number): Pt[] {
  if (shape === 'rect') {
    const w = hw + gap;
    const h = hh + gap;
    const rad = Math.min(w, h) * 0.06 + gap;
    const pts: Pt[] = [];
    const corners: [number, number, number][] = [
      [w - rad, -h + rad, -Math.PI / 2],
      [w - rad, h - rad, 0],
      [-w + rad, h - rad, Math.PI / 2],
      [-w + rad, -h + rad, Math.PI],
    ];
    for (let ci = 0; ci < 4; ci++) {
      const [cx, cy, a0] = corners[ci];
      for (let k = 0; k <= 8; k++) {
        const a = a0 + (k / 8) * (Math.PI / 2);
        pts.push([cx + rad * Math.cos(a), cy + rad * Math.sin(a)]);
      }
      // Straight edge to the next corner, about every 2 mm.
      const next = corners[(ci + 1) % 4];
      const a1 = a0 + Math.PI / 2;
      const from: Pt = [cx + rad * Math.cos(a1), cy + rad * Math.sin(a1)];
      const to: Pt = [next[0] + rad * Math.cos(next[2]), next[1] + rad * Math.sin(next[2])];
      const n = Math.max(1, Math.floor(dist(from, to) / 20));
      for (let k = 1; k < n; k++) pts.push([from[0] + ((to[0] - from[0]) * k) / n, from[1] + ((to[1] - from[1]) * k) / n]);
    }
    return pts;
  }
  const rx = (shape === 'circle' ? Math.min(hw, hh) : hw) + gap;
  const ry = (shape === 'circle' ? Math.min(hw, hh) : hh) + gap;
  const N = Math.max(72, Math.ceil((2 * Math.PI * Math.max(rx, ry)) / 15));
  return Array.from({ length: N }, (_, i) => [rx * Math.cos((i / N) * 2 * Math.PI), ry * Math.sin((i / N) * 2 * Math.PI)] as Pt);
}

/** Two rails of even width along a closed centre line. */
export function ringRails(centre: Pt[], width: number): { a: Pt[]; b: Pt[] } {
  const n = centre.length;
  const normal = (i: number): Pt => {
    const p = centre[(i - 1 + n) % n];
    const q = centre[(i + 1) % n];
    const L = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
    return [-(q[1] - p[1]) / L, (q[0] - p[0]) / L];
  };
  const a = centre.map((p, i) => [Math.round(p[0] + (normal(i)[0] * width) / 2), Math.round(p[1] + (normal(i)[1] * width) / 2)] as Pt);
  const b = centre.map((p, i) => [Math.round(p[0] - (normal(i)[0] * width) / 2), Math.round(p[1] - (normal(i)[1] * width) / 2)] as Pt);
  return { a: [...a, a[0]], b: [...b, b[0]] };
}

/** Darkness below which flash leaves the fabric bare. */
const FLASH_CUT = 0.2;

export function flashPhoto(
  img: RasterImage,
  o: { size: number; rowGap: number; hex: string; shape: FlashShape; frame: boolean; frameHex: string; threads: Thread[] },
): { objects: StitchObject[]; threads: Thread[]; preview: Uint8ClampedArray } {
  const f = frameOf(img, o.size);
  const width = 30;
  const gap = 10;
  // With a frame, the photo shrinks so the frame's outer edge meets the chosen size.
  const inset = o.frame ? gap + width : 0;
  const sw = Math.max(50, f.hw - inset);
  const sh = Math.max(50, f.hh - inset);
  const inside = flashInside(o.shape, sw, sh);
  const rowGap = Math.max(6, o.rowGap);
  const step = Math.max(5, rowGap * 0.6);
  /** Zigzag height 0–1 for a darkness: light parts are left as fabric, so the photo keeps its range. */
  const amp = (d: number) => (d < FLASH_CUT ? -1 : ((d - FLASH_CUT) / (1 - FLASH_CUT)) ** 1.1);
  // Rows of zigzag across the shape, wider where the photo is darker (sewn back and forth).
  const data: number[] = [];
  let last: Pt | null = null;
  let row = 0;
  for (let y = -f.hh + rowGap / 2; y <= f.hh; y += rowGap, row++) {
    const fwd = row % 2 === 0;
    let run: Pt[] = [];
    const flush = () => {
      if (run.length >= 3) {
        if (last && dist(last, run[0]) > 30) data.push(last[0], last[1], CMD.TRIM);
        data.push(Math.round(run[0][0]), Math.round(run[0][1]), CMD.JUMP);
        for (const [x, yy] of run) data.push(Math.round(x), Math.round(yy), CMD.STITCH);
        last = run[run.length - 1];
      }
      run = [];
    };
    let k = 0;
    for (let xi = 0; xi <= (2 * f.hw) / step; xi++, k++) {
      const x = fwd ? -f.hw + xi * step : f.hw - xi * step;
      const a = inside(x, y) ? amp(f.dark(x, y)) : -1;
      if (a < 0) {
        flush();
        continue;
      }
      run.push([x, y + (rowGap / 2) * a * (k % 2 ? 1 : -1)]);
    }
    flush();
  }
  let threads = o.threads;
  const objects: StitchObject[] = [];
  const t1 = ensureThread(threads, o.hex);
  threads = t1.threads;
  if (data.length) objects.push(stitchesObject(`Photo flash · ${colorName(o.hex)}`, data, t1.id));
  let frameRails: { a: Pt[]; b: Pt[] } | null = null;
  if (o.frame) {
    const t2 = ensureThread(threads, o.frameHex);
    threads = t2.threads;
    frameRails = ringRails(flashFrameLine(o.shape, sw, sh, gap + width / 2), width);
    objects.push({
      id: newId('o'),
      name: `Frame · ${colorName(o.frameHex)}`,
      type: 'satin',
      thread: t2.id,
      visible: true,
      locked: false,
      geometry: { kind: 'satin', railA: { kind: 'polyline', points: frameRails.a }, railB: { kind: 'polyline', points: frameRails.b }, rungs: 'auto' },
      params: { shortStitches: true },
      advanced: { underlay: 'inherit', pullComp: 'inherit', tieIn: true, tieOff: true, trimBefore: false, trimAfter: true },
    });
  }
  // Preview: fabric inside the shape, shaded by the thread like the rows will.
  const { width: w, height: h } = img;
  const toWorld = (px: number, py: number): Pt => [(px + 0.5 - w / 2) * f.scale, (py + 0.5 - h / 2) * f.scale];
  // Fabric shows inside the frame's outer edge, dark (not sewn) outside it.
  const outer = flashInside(o.shape, sw + inset, sh + inset);
  const preview = fabricPreview(img, (px, py) => outer(...toWorld(px, py)));
  const ink = hexRgb(o.hex);
  for (let py = 0; py < h; py++)
    for (let px = 0; px < w; px++) {
      const [x, y] = toWorld(px, py);
      if (!inside(x, y)) continue;
      const z = amp(f.dark(x, y));
      if (z < 0) continue;
      // A straight row covers about a third; a full zigzag nearly all.
      const a = Math.min(1, 0.3 + 0.65 * z);
      const k = (py * w + px) * 4;
      for (let c = 0; c < 3; c++) preview[k + c] = preview[k + c] * (1 - a) + ink[c] * a;
    }
  if (frameRails) {
    const centre = flashFrameLine(o.shape, sw, sh, gap + width / 2).map(([x, y]) => [x / f.scale + w / 2, y / f.scale + h / 2] as Pt);
    drawLine(preview, w, h, [...centre, centre[0]], hexRgb(o.frameHex), width / 2 / f.scale);
  }
  return { objects, threads, preview };
}
