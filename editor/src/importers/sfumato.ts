/**
 * Sfumato: a photo drawn by thread that wanders. Each thread is one line that turns and crosses
 * itself, close together where the picture needs that colour and far apart where it does not;
 * several shades laid over each other blend, with no rows or edges to see.
 *
 * The method, its numbers and what they were measured on are the command line tool's
 * (trace/sfumato.py): shares of thread per place that mix to the picture's colour in linear
 * light, the thread length that covers each share, then a line that goes where thread is missing.
 *
 * Works in mm; the picture is centred on the origin, y points down.
 */
import { rawLines } from '../engine/rawLines';
import { rng } from '../engine/stipple';
import type { P } from '../engine/geom';
import { colorName, ensureThread, newId, rgbToHex } from '../model/project';
import type { StitchObject, Thread } from '../model/types';
import type { RasterImage, RGB } from './autoDigitize';

/** Side of a cell of the working picture: about one thread. */
const WORK = 0.4;
const THREAD = 0.37;
/** Share of thread in the darkest place. */
const MAX_COVER = 0.92;
/** Lines that keep clear of each other need less thread than random ones for the same cover. */
const EVENNESS = 0.72;
/** How much a thread's own nearness to the colour counts. */
const NEAR = 0.4;
/** Threads closer than this (CIE76) are one. */
const LEAST_DE = 10;
/** Under this share a thread is left out of a place. */
const MIN_SHARE = 0.1;
const STEPS = [1.0, 1.7, 2.6];
const MAX_STEP = 2.6;
const DIRECTIONS = 24;
/** Narrowest strip one pass of the line serves, and half the widest. */
const STRIP = 0.8;
const MAX_REACH = 3;
/** A move this short is sewn; a longer one is a jump. */
const WALK = 5;
/** A line with less thread than this is not sewn. */
const MIN_PIECE = 8;
export const MAX_SFUMATO_STITCHES = 60_000;
export const MAX_SFUMATO_THREADS = 8;

const lin = (v: number) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4);
const srgb = (v: number) => {
  const c = Math.max(0, Math.min(1, v));
  return Math.round(255 * (c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055));
};
const linear = (c: ArrayLike<number>): RGB => [lin(c[0]), lin(c[1]), lin(c[2])];
const luminance = (c: RGB) => {
  const [r, g, b] = linear(c);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
function lab(c: ArrayLike<number>): RGB {
  const [r, g, b] = linear(c);
  const f = (t: number) => (t > 216 / 24389 ? Math.cbrt(t) : ((24389 / 27) * t + 16) / 116);
  const x = f((0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047);
  const y = f(0.2126729 * r + 0.7151522 * g + 0.072175 * b);
  const z = f((0.0193339 * r + 0.119192 * g + 0.9503041 * b) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
const d2 = (a: RGB, b: RGB) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2;

/** A small copy of the picture: colours (0-255) and what is not to be sewn. */
export interface Small {
  w: number;
  h: number;
  rgb: Float32Array;
  bare: Uint8Array;
}

/** Blur by about one cell, `n` values in each cell. */
function soften(a: Float32Array, w: number, h: number, n: number): Float32Array {
  const k = [0.0545, 0.2442, 0.4026, 0.2442, 0.0545]; // gaussian, sigma 1
  let src = a;
  for (const [dx, dy] of [[1, 0], [0, 1]]) {
    const out = new Float32Array(src.length);
    for (let y = 0; y < h; y++)
      for (let x = 0; x < w; x++)
        for (let j = -2; j <= 2; j++) {
          const at = (Math.max(0, Math.min(h - 1, y + j * dy)) * w + Math.max(0, Math.min(w - 1, x + j * dx))) * n;
          for (let c = 0; c < n; c++) out[(y * w + x) * n + c] += src[at + c] * k[j + 2];
        }
    src = out;
  }
  return src;
}

export function shrink(img: RasterImage, wMm: number, hMm: number, fabric: RGB, skip?: Uint8Array): Small {
  const w = Math.max(4, Math.round(wMm / WORK));
  const h = Math.max(4, Math.round(hMm / WORK));
  const rgb = new Float32Array(w * h * 3);
  const bare = new Uint8Array(w * h);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const [x0, y0] = [Math.floor((x * img.width) / w), Math.floor((y * img.height) / h)];
      const [x1, y1] = [Math.max(x0 + 1, Math.floor(((x + 1) * img.width) / w)), Math.max(y0 + 1, Math.floor(((y + 1) * img.height) / h))];
      const sum = [0, 0, 0];
      let n = 0;
      for (let j = y0; j < y1; j++)
        for (let i = x0; i < x1; i++) {
          const k = j * img.width + i;
          if (img.data[k * 4 + 3] < 128 || skip?.[k]) continue;
          for (let c = 0; c < 3; c++) sum[c] += img.data[k * 4 + c];
          n++;
        }
      const at = y * w + x;
      bare[at] = n * 2 < (x1 - x0) * (y1 - y0) ? 1 : 0;
      for (let c = 0; c < 3; c++) rgb[at * 3 + c] = n ? sum[c] / n : fabric[c];
    }
  return { w, h, rgb: soften(rgb, w, h, 3), bare };
}

/** Up to n threads: the picture's own main colours, none nearly the same as another. */
export function pickShades(s: Small, fabric: RGB, n: number): RGB[] {
  // Each 8-level colour once, weighted by the root of its area: a large background must not
  // take every thread.
  const bins = new Map<number, { rgb: RGB; n: number }>();
  const own = lab(fabric);
  const collect = (all: boolean) => {
    for (let i = 0; i < s.bare.length; i++) {
      const c: RGB = [s.rgb[i * 3], s.rgb[i * 3 + 1], s.rgb[i * 3 + 2]];
      if (s.bare[i] || (!all && d2(lab(c), own) < 36)) continue;
      const key = (Math.floor(c[0] / 8) << 10) | (Math.floor(c[1] / 8) << 5) | Math.floor(c[2] / 8);
      const b = bins.get(key) ?? { rgb: [0, 0, 0], n: 0 };
      const l = linear(c);
      for (let k = 0; k < 3; k++) b.rgb[k] += l[k];
      b.n++;
      bins.set(key, b);
    }
  };
  collect(false);
  const cells = [...bins.values()].map((b) => {
    const mean: RGB = [b.rgb[0] / b.n, b.rgb[1] / b.n, b.rgb[2] / b.n];
    return { lin: mean, lab: lab(mean.map(srgb)), n: b.n, weight: Math.sqrt(b.n) };
  });
  if (!cells.length) return [];
  // k-means from the biggest colour, each next start the one worst served so far.
  let centres = [cells.reduce((a, b) => (b.n > a.n ? b : a)).lab];
  while (centres.length < Math.min(n, cells.length)) {
    const cost = (c: (typeof cells)[number]) => Math.min(...centres.map((m) => d2(m, c.lab))) * c.weight;
    centres.push(cells.reduce((a, b) => (cost(b) > cost(a) ? b : a)).lab);
  }
  const nearest = (c: RGB) => centres.reduce((bi, m, i) => (d2(m, c) < d2(centres[bi], c) ? i : bi), 0);
  for (let round = 0; round < 25; round++) {
    const sum = centres.map(() => [0, 0, 0, 0]);
    for (const c of cells) {
      const t = sum[nearest(c.lab)];
      for (let k = 0; k < 3; k++) t[k] += c.lab[k] * c.weight;
      t[3] += c.weight;
    }
    centres = centres.map((m, i) => (sum[i][3] ? ([sum[i][0] / sum[i][3], sum[i][1] / sum[i][3], sum[i][2] / sum[i][3]] as RGB) : m));
  }
  const groups = centres.map((m) => ({ lab: m, lin: [0, 0, 0], n: 0 }));
  for (const c of cells) {
    const g = groups[nearest(c.lab)];
    for (let k = 0; k < 3; k++) g.lin[k] += c.lin[k] * c.n;
    g.n += c.n;
  }
  const kept: typeof groups = [];
  for (const g of groups.filter((x) => x.n).sort((a, b) => b.n - a.n)) if (kept.every((k) => d2(k.lab, g.lab) >= LEAST_DE ** 2)) kept.push(g);
  return kept.map((g) => g.lin.map((v) => srgb(v / g.n)) as RGB);
}

/**
 * Visible share of each thread, so that fabric and threads mix to the colour: least squares with
 * every share >= 0 and their sum at most MAX_COVER, by projected gradient. Of the mixes that match
 * alike, the one of threads near the colour itself wins: cream thread laid close looks smooth
 * where the same tone in a few black lines looks like wire.
 */
export function shareSolver(fabric: RGB, threads: RGB[]): (colour: ArrayLike<number>) => number[] {
  const n = threads.length;
  const fab = linear(fabric);
  const lins = threads.map(linear);
  const A = lins.map((t) => t.map((v, c) => v - fab[c]));
  const G = A.map((a, i) => A.map((b, j) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + (i === j ? 1e-4 : 0)));
  // Largest eigenvalue, by powers.
  let v: number[] = new Array(n).fill(1);
  let top = 1;
  for (let k = 0; k < 60; k++) {
    const u = G.map((row) => row.reduce((s, g, j) => s + g * v[j], 0));
    top = Math.hypot(...u) || 1e-4;
    v = u.map((x) => x / top);
  }
  const step = 1 / (top * 1.02);
  const even = (c: ArrayLike<number>) => [0, 1, 2].map((i) => Math.sqrt(Math.max(0, Math.min(1, c[i])))) as RGB;
  const evens = lins.map(even);
  const evenFab = even(fab);
  return (colour) => {
    const want = linear(colour);
    const seen = even(want);
    const off = d2(evenFab, seen);
    const Ab = A.map((a, i) => a.reduce((s, x, c) => s + x * (want[c] - fab[c]), 0) - (NEAR / 2) * (d2(evens[i], seen) - off) - 1e-4);
    let c: number[] = new Array(n).fill(0);
    let y = c;
    let t = 1;
    let still = 0;
    for (let k = 0; k < 250; k++) {
      const next = project(y.map((yi, i) => yi - step * (G[i].reduce((s, g, j) => s + g * y[j], 0) - Ab[i])));
      const t2 = (1 + Math.sqrt(1 + 4 * t * t)) / 2;
      let moved = 0;
      y = next.map((x, i) => {
        moved = Math.max(moved, Math.abs(x - c[i]));
        return x + ((t - 1) / t2) * (x - c[i]);
      });
      [c, t] = [next, t2];
      // Once can be the cap holding a step that momentum made; twice is the answer.
      still = moved < 1e-7 ? still + 1 : 0;
      if (still > 1) break;
    }
    return c;
  };
}

/** Nearest point with every entry >= 0 and their sum <= MAX_COVER. */
function project(v: number[]): number[] {
  const out = v.map((x) => Math.max(0, x));
  if (out.reduce((s, x) => s + x, 0) <= MAX_COVER) return out;
  const u = [...v].sort((a, b) => b - a);
  let sum = 0;
  let theta = 0;
  u.forEach((x, i) => {
    sum += x;
    const th = (sum - MAX_COVER) / (i + 1);
    if (x > th) theta = th;
  });
  return v.map((x) => Math.max(0, x - theta));
}

/** Thread length per area (mm per mm²) that shows `share` once later threads have hidden `hidden` of what is sewn. */
export function demand(share: number, hidden: number): number {
  if (share < MIN_SHARE) return 0;
  const own = Math.max(0, Math.min(0.95, share / Math.max(1 - hidden, 0.15)));
  return (-EVENNESS * Math.log(1 - own)) / THREAD;
}

/**
 * Demand map (mm of thread per mm²) to lines of needle points (mm).
 *
 * One pass of the line serves a strip 1/demand wide: in a pale area it takes the demand from far
 * to each side, so the next pass keeps its distance; in a dark one it takes a part, and the line
 * comes back until less than half a pass is missing.
 */
export function wander(want: Float64Array, w: number, h: number, seed: number, budget = MAX_SFUMATO_STITCHES): P[][] {
  const rand = rng(seed + 1);
  const [W, H] = [w * WORK, h * WORK];
  const brushes: { r: number; k: Float64Array }[] = [];
  for (let r = 1; r <= Math.floor(MAX_REACH / WORK); r++) {
    const k = new Float64Array((2 * r + 1) ** 2);
    let sum = 0;
    for (let y = -r, i = 0; y <= r; y++) for (let x = -r; x <= r; x++, i++) sum += k[i] = Math.max(0, Math.min(1, 1.25 - Math.hypot(x, y) / (r + 0.5)));
    brushes.push({ r, k: k.map((v) => v / sum) });
  }
  const pad = Math.max(Math.ceil(MAX_STEP / WORK), brushes.length) + 2;
  const pw = w + 2 * pad;
  const left = new Float64Array(pw * (h + 2 * pad));
  const perUnit = new Float64Array(left.length);
  const unit = new Float64Array(left.length);
  const radius = new Uint8Array(left.length).fill(1);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const v = want[y * w + x];
      if (!(v > 0)) continue;
      const i = (y + pad) * pw + x + pad;
      left[i] = v;
      unit[i] = Math.min(v, 1 / STRIP);
      perUnit[i] = 1 / unit[i];
      radius[i] = Math.max(1, Math.min(brushes.length, Math.round(0.5 / unit[i] / WORK)));
    }
  const cell = (x: number, y: number) => (Math.floor(y / WORK) + pad) * pw + Math.floor(x / WORK) + pad;
  const lay = (x0: number, y0: number, x1: number, y1: number) => {
    const len = Math.hypot(x1 - x0, y1 - y0);
    const n = Math.max(2, Math.floor(len / (WORK * 0.9)));
    const amount = len / n / (WORK * WORK);
    for (let i = 0; i < n; i++) {
      const t = (i + 0.5) / n;
      const at = cell(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t);
      const { r, k } = brushes[radius[at] - 1];
      for (let y = -r, j = 0; y <= r; y++) for (let x = -r; x <= r; x++, j++) left[at + y * pw + x] -= amount * k[j];
    }
  };
  const block = Math.max(1, Math.round(1.2 / WORK));
  /** The closest place still missing half a pass. */
  const nearest = (from: P | null): P | null => {
    let best: P | null = null;
    let score = Infinity;
    for (let by = 0; by < h; by += block)
      for (let bx = 0; bx < w; bx += block) {
        let sum = 0;
        for (let y = by; y < Math.min(h, by + block); y++)
          for (let x = bx; x < Math.min(w, bx + block); x++) {
            const i = (y + pad) * pw + x + pad;
            sum += Math.max(-1, Math.min(3, left[i] * perUnit[i]));
          }
        const mean = sum / (block * block);
        if (mean <= 0.5) continue;
        const p: P = [Math.min((bx + block / 2) * WORK, W - 1e-6), Math.min((by + block / 2) * WORK, H - 1e-6)];
        const s = from ? Math.hypot(p[0] - from[0], p[1] - from[1]) - 0.4 * mean : -mean;
        if (s < score) [best, score] = [p, s];
      }
    return best;
  };

  const lines: P[][] = [];
  let line: P[] = [];
  let at: P | null = null;
  let heading = 0;
  let laid = 0;
  while (laid < budget) {
    if (at) {
      // The fan is turned a little differently each time, so no direction repeats.
      const turned = ((2 * Math.PI) / DIRECTIONS) * ((laid % 5) / 5);
      let best: P | null = null;
      let bestAngle = 0;
      let bestGot = 0;
      let score = -1e9;
      for (const s of STEPS)
        for (let d = 0; d < DIRECTIONS; d++) {
          const a = (2 * Math.PI * d) / DIRECTIONS + turned;
          const [dx, dy] = [s * Math.cos(a), s * Math.sin(a)];
          const e: P = [at[0] + dx, at[1] + dy];
          const chance = rand() * 0.3;
          if (e[0] < 0 || e[1] < 0 || e[0] >= W || e[1] >= H) continue;
          let got = 0;
          for (let i = 0; i < 6; i++) {
            const k = cell(at[0] + (dx * (i + 0.5)) / 6, at[1] + (dy * (i + 0.5)) / 6);
            got += Math.max(-1.5, Math.min(2.5, left[k] * perUnit[k]));
          }
          got /= 6;
          let turn = Math.abs(a - heading) % (2 * Math.PI);
          if (turn > Math.PI) turn = 2 * Math.PI - turn;
          // Smooth turns; doubling straight back over itself is the last choice.
          const v = got * (0.8 + 0.1 * s) - 1.6 * (turn / Math.PI) ** 2 - (turn > 2.6 ? 1.5 : 0) + chance;
          if (v > score) [score, best, bestAngle, bestGot] = [v, e, a, got];
        }
      if (best && bestGot > 0.4) {
        lay(at[0], at[1], best[0], best[1]);
        line.push(best);
        [at, heading] = [best, bestAngle];
        laid++;
        continue;
      }
    }
    const go = nearest(at);
    if (!go) break;
    const far = at ? Math.hypot(go[0] - at[0], go[1] - at[1]) : Infinity;
    if (!at || far > WALK) {
      if (line.length) lines.push(line);
      line = [go];
    } else {
      const n = Math.max(1, Math.ceil(far / MAX_STEP));
      for (let k = 1; k <= n; k++) line.push([at[0] + ((go[0] - at[0]) * k) / n, at[1] + ((go[1] - at[1]) * k) / n]);
      lay(at[0], at[1], go[0], go[1]);
      laid += n;
    }
    // Should the fan find nothing there either, the search must move on.
    const c = cell(go[0], go[1]);
    const less = 0.3 * unit[c];
    for (let y = -1; y <= 1; y++) for (let x = -1; x <= 1; x++) left[c + y * pw + x] -= less;
    at = go;
  }
  if (line.length) lines.push(line);
  const len = (l: P[]) => l.reduce((s, p, i) => (i ? s + Math.hypot(p[0] - l[i - 1][0], p[1] - l[i - 1][1]) : 0), 0);
  const clean = lines.map((l) => l.filter((p, i, all) => i === 0 || Math.hypot(p[0] - all[i - 1][0], p[1] - all[i - 1][1]) >= 0.4));
  return inOrder(clean.filter((l) => len(l) >= MIN_PIECE));
}

/** Nearest next, each line turned to start nearer the last end. */
function inOrder(lines: P[][]): P[][] {
  const left = [...lines];
  const out: P[][] = left.splice(0, 1);
  while (left.length) {
    const last = out[out.length - 1];
    const e = last[last.length - 1];
    const far = (p: P) => Math.hypot(p[0] - e[0], p[1] - e[1]);
    let bi = 0;
    let bd = Infinity;
    left.forEach((l, i) => {
      const d = Math.min(far(l[0]), far(l[l.length - 1]));
      if (d < bd) [bd, bi] = [d, i];
    });
    const l = left.splice(bi, 1)[0];
    out.push(far(l[0]) <= far(l[l.length - 1]) ? l : l.reverse());
  }
  return out;
}

export interface SfumatoOptions {
  /** Longest side (0.1 mm). */
  size: number;
  colors: number;
  /** Thread laid, 1 = what the picture's tones ask for. */
  density: number;
  fabric: RGB;
  /** Pixels of the picture to leave bare (its background). */
  skip?: Uint8Array;
  threads: Thread[];
}

export function sfumatoPhoto(img: RasterImage, o: SfumatoOptions): { objects: StitchObject[]; threads: Thread[]; palette: RGB[]; preview: Uint8ClampedArray; full: boolean } {
  const mm = o.size / 10 / Math.max(img.width, img.height);
  const [wMm, hMm] = [img.width * mm, img.height * mm];
  const small = shrink(img, wMm, hMm, o.fabric, o.skip);
  const { w, h } = small;
  // Nearest the fabric first, the strongest contrast on top.
  const own = luminance(o.fabric);
  const shades = pickShades(small, o.fabric, Math.max(1, Math.min(MAX_SFUMATO_THREADS, o.colors))).sort((a, b) => Math.abs(luminance(a) - own) - Math.abs(luminance(b) - own));
  const n = shades.length;
  const solve = n ? shareSolver(o.fabric, shades) : () => [];
  // Many cells have nearly the same colour: each is worked out once.
  const known = new Map<number, number[]>();
  let share: Float32Array = new Float32Array(w * h * n);
  for (let i = 0; i < w * h; i++) {
    const c = [0, 1, 2].map((k) => Math.min(63, Math.round(small.rgb[i * 3 + k] / 4)));
    const key = (c[0] << 12) | (c[1] << 6) | c[2];
    let s = known.get(key);
    if (!s) known.set(key, (s = solve(c.map((v) => Math.min(255, v * 4)))));
    share.set(s, i * n);
  }
  // What one line can follow: smaller specks of a shade come out as scattered bits of thread.
  if (n) share = soften(share, w, h, n);
  for (let i = 0; i < share.length; i++) if (share[i] < MIN_SHARE || small.bare[Math.floor(i / n)]) share[i] = 0;

  let threads = o.threads;
  const objects: StitchObject[] = [];
  let left = MAX_SFUMATO_STITCHES;
  shades.forEach((rgb, t) => {
    const want = new Float64Array(w * h);
    for (let i = 0; i < w * h; i++) {
      let later = 0;
      for (let k = t + 1; k < n; k++) later += share[i * n + k];
      want[i] = demand(share[i * n + t], later) * o.density;
    }
    const lines = left > 0 ? wander(want, w, h, t, left) : [];
    if (!lines.length) return;
    left -= lines.reduce((s, l) => s + l.length, 0);
    const res = ensureThread(threads, rgbToHex(...rgb));
    threads = res.threads;
    const data = rawLines(lines.map((l) => l.map(([x, y]) => [(x - wMm / 2) * 10, (y - hMm / 2) * 10] as P)));
    objects.push({ id: newId('o'), name: `Sfumato · ${colorName(rgbToHex(...rgb))}`, type: 'stitches', thread: res.id, visible: true, locked: false, geometry: { kind: 'stitches', data }, params: {}, advanced: {} });
  });

  // Preview: the mix of thread and fabric each place comes to.
  const fab = linear(o.fabric);
  const lins = shades.map(linear);
  const mixed = new Uint8ClampedArray(w * h * 3);
  for (let i = 0; i < w * h; i++) {
    let cover = 0;
    for (let k = 0; k < n; k++) cover += share[i * n + k];
    for (let c = 0; c < 3; c++) {
      let v = fab[c] * (1 - cover);
      for (let k = 0; k < n; k++) v += share[i * n + k] * lins[k][c];
      mixed[i * 3 + c] = srgb(v);
    }
  }
  const preview = new Uint8ClampedArray(img.width * img.height * 4);
  for (let y = 0; y < img.height; y++)
    for (let x = 0; x < img.width; x++) {
      const i = Math.floor((y * h) / img.height) * w + Math.floor((x * w) / img.width);
      const at = (y * img.width + x) * 4;
      if (small.bare[i]) preview.set([44, 44, 44, 255], at);
      else preview.set([mixed[i * 3], mixed[i * 3 + 1], mixed[i * 3 + 2], 255], at);
    }
  return { objects, threads, palette: shades, preview, full: left <= 0 };
}

/** The background: pixels of its colour that join up with the picture's border. */
export function borderPart(labels: Int16Array, w: number, h: number, label: number): Uint8Array {
  const out = new Uint8Array(w * h);
  const queue: number[] = [];
  const add = (i: number) => {
    if (labels[i] !== label || out[i]) return;
    out[i] = 1;
    queue.push(i);
  };
  for (let x = 0; x < w; x++) add(x), add((h - 1) * w + x);
  for (let y = 0; y < h; y++) add(y * w), add(y * w + w - 1);
  while (queue.length) {
    const i = queue.pop()!;
    const x = i % w;
    if (x > 0) add(i - 1);
    if (x < w - 1) add(i + 1);
    if (i >= w) add(i - w);
    if (i < (h - 1) * w) add(i + w);
  }
  return out;
}
