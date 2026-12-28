import {
  cumulative,
  dist,
  lerp,
  offsetPolyline,
  polylineLength,
  railPoints,
  resampleByParam,
  signedArea,
  sub,
  type P,
} from './geom';
import type { RailGeometry } from '../model/types';
import { splitStitch } from './fill';
import { runStitches } from './run';

/** A satin column as densely paired rail samples: a[i] faces b[i]. */
export interface Column {
  a: P[];
  b: P[];
  closed: boolean;
}

const SAMPLE = 2; // 0.2 mm between samples

export function columnFromRails(railA: RailGeometry, railB: RailGeometry): Column {
  const A = railPoints(railA);
  const B = railPoints(railB);
  const closed = A.closed && B.closed;
  let ap = A.points;
  let bp = B.points;
  if (closed) {
    // Same orientation, then start B at the point nearest A's start.
    if (Math.sign(signedArea(ap)) !== Math.sign(signedArea(bp))) bp = [...bp].reverse();
    let best = 0;
    let bd = Infinity;
    bp.forEach((p, i) => {
      const d = dist(p, ap[0]);
      if (d < bd) {
        bd = d;
        best = i;
      }
    });
    bp = [...bp.slice(best), ...bp.slice(0, best)];
    const n = Math.ceil(Math.max(polylineLength(ap, true), polylineLength(bp, true)) / SAMPLE);
    const a = resampleByParam(ap, true, n);
    const b = resampleByParam(bp, true, n);
    return { a: [...a, a[0]], b: [...b, b[0]], closed: true };
  }
  // Open rails: same direction.
  if (
    dist(ap[0], bp[0]) + dist(ap[ap.length - 1], bp[bp.length - 1]) >
    dist(ap[0], bp[bp.length - 1]) + dist(ap[ap.length - 1], bp[0])
  ) {
    bp = [...bp].reverse();
  }
  if (ap.length === bp.length && ap.length > 2) {
    // Equal vertex counts: every vertex pair is a rung, interpolate piecewise.
    const a: P[] = [];
    const b: P[] = [];
    for (let i = 1; i < ap.length; i++) {
      const n = Math.max(1, Math.ceil(Math.max(dist(ap[i - 1], ap[i]), dist(bp[i - 1], bp[i])) / SAMPLE));
      for (let k = i === 1 ? 0 : 1; k <= n; k++) {
        a.push(lerp(ap[i - 1], ap[i], k / n));
        b.push(lerp(bp[i - 1], bp[i], k / n));
      }
    }
    return { a, b, closed: false };
  }
  const n = Math.max(2, Math.ceil(Math.max(polylineLength(ap), polylineLength(bp)) / SAMPLE) + 1);
  return { a: resampleByParam(ap, false, n), b: resampleByParam(bp, false, n), closed: false };
}

/** A column of `width` centered on a path. */
export function columnFromPath(points: P[], closed: boolean, width: number): Column {
  const total = polylineLength(points, closed);
  const n = Math.max(2, Math.ceil(total / 10) + (closed ? 0 : 1));
  const center = resampleByParam(points, closed, n);
  const a = offsetPolyline(center, width / 2, closed);
  const b = offsetPolyline(center, -width / 2, closed);
  if (closed) return { a: [...a, a[0]], b: [...b, b[0]], closed };
  return { a, b, closed };
}

export function reverseColumn(c: Column): Column {
  return { a: [...c.a].reverse(), b: [...c.b].reverse(), closed: c.closed };
}

export function columnWidth(c: Column): number {
  let s = 0;
  for (let i = 0; i < c.a.length; i++) s += dist(c.a[i], c.b[i]);
  return c.a.length ? s / c.a.length : 0;
}

interface Sampler {
  total: number;
  at(s: number): { a: P; b: P; ia: number; ib: number };
}

function sampler(c: Column): Sampler {
  const mid = c.a.map((p, i) => lerp(p, c.b[i], 0.5));
  const cum = cumulative(mid);
  const ca = cumulative(c.a);
  const cb = cumulative(c.b);
  const total = cum[cum.length - 1];
  return {
    total,
    at(s: number) {
      let lo = 0;
      let hi = cum.length - 1;
      if (s <= 0) hi = 1;
      else if (s >= total) lo = cum.length - 2;
      else {
        while (hi - lo > 1) {
          const m = (lo + hi) >> 1;
          if (cum[m] <= s) lo = m;
          else hi = m;
        }
      }
      lo = Math.max(0, lo);
      hi = Math.min(cum.length - 1, Math.max(hi, lo + 1));
      const t = Math.max(0, Math.min(1, (s - cum[lo]) / (cum[hi] - cum[lo] || 1)));
      return {
        a: lerp(c.a[lo], c.a[hi], t),
        b: lerp(c.b[lo], c.b[hi], t),
        ia: ca[lo] + (ca[hi] - ca[lo]) * t,
        ib: cb[lo] + (cb[hi] - cb[lo]) * t,
      };
    },
  };
}

export interface SatinOptions {
  /** Spacing between satin stitches on the same side, 0.1 mm. */
  density: number;
  pullComp: number;
  shortStitches: boolean;
  splitAbove: number;
  /** Plain satin, or a decorative style (see ObjectParams.satinStyle). */
  style?: 'plain' | 'zigzag' | 's' | 'swirl' | 'fur' | 'merrow';
  seed?: number;
  /** Spacing follows the width: about 15 % closer below 2 mm, up to 25 % more open at 6 mm and wider. */
  autoSpacing?: boolean;
  /** Spacing at the far end (0.1 mm): it changes evenly from `density` along the column. */
  densityEnd?: number;
}

/** Spacing factor for a column this wide (0.1 mm), for automatic satin spacing. */
export function autoSpacingFactor(w: number): number {
  if (w <= 20) return 0.85;
  if (w >= 60) return 1.25;
  return 0.85 + ((w - 20) / 40) * 0.4;
}

/** Small deterministic random numbers (0–1) for the fur edge. */
function rng(seed: number): () => number {
  let x = (seed * 2654435761) >>> 0 || 1;
  return () => {
    x ^= x << 13;
    x ^= x >>> 17;
    x ^= x << 5;
    return ((x >>> 0) % 10000) / 10000;
  };
}

/** Zigzag satin stitches across a column. */
export function satinStitches(c: Column, o: SatinOptions): P[] {
  if (c.a.length < 2) return [];
  const sm = sampler(c);
  if (sm.total < 1) return [];
  const style = o.style ?? 'plain';
  if (style === 'merrow') return merrowStitches(c, sm, o);
  // Open zigzag: stitches about as far apart as the column is wide, at roughly 45°.
  const widthHere = dist(sm.at(sm.total / 2).a, sm.at(sm.total / 2).b);
  const step = style === 'zigzag' ? Math.max(Math.max(1, o.density) / 2, widthHere / 2) : Math.max(1, o.density) / 2;
  let n = Math.max(2, Math.round(sm.total / step));
  const pts: P[] = [];
  let samples = Array.from({ length: n + 1 }, (_, k) => sm.at((sm.total * k) / n));
  const varying = !!o.densityEnd && Math.abs(o.densityEnd - o.density) > 0.5 && style !== 'zigzag';
  if ((o.autoSpacing && style === 'plain') || varying) {
    // March along the column with a step that follows the local width, and/or changes from
    // one end to the other (variable density).
    const at: ReturnType<Sampler['at']>[] = [sm.at(0)];
    for (let pos = 0; pos < sm.total; ) {
      const here = sm.at(pos);
      const t = pos / sm.total;
      const base = varying ? Math.max(1, o.density + (o.densityEnd! - o.density) * t) / 2 : step;
      pos = Math.min(sm.total, pos + base * (o.autoSpacing && style === 'plain' ? autoSpacingFactor(dist(here.a, here.b)) : 1));
      at.push(sm.at(pos));
    }
    samples = at;
    n = at.length - 1;
  }
  const rand = rng(o.seed ?? 1);
  // Swirl: one rail's needle points run ahead of, then behind, the other's.
  const swirl = (k: number) => {
    if (style !== 'swirl') return null;
    const period = Math.max(40, widthHere * 3);
    const shift = widthHere * 0.6 * Math.sin((2 * Math.PI * (sm.total * k)) / n / period);
    return sm.at(Math.max(0, Math.min(sm.total, (sm.total * k) / n + shift)));
  };
  for (let k = 0; k <= n; k++) {
    let s = samples[k];
    const onA = k % 2 === 0;
    const sw = !onA ? swirl(k) : null;
    if (sw) s = { ...s, b: sw.b };
    let p = onA ? s.a : s.b;
    const other = onA ? s.b : s.a;
    // Fur: stitches on the A side stop short by a random amount, leaving a ragged edge.
    if (style === 'fur' && onA) p = lerp(other, p, 1 - rand() * 0.45);
    // Pull compensation: widen each stitch outward.
    const w = dist(p, other);
    if (w > 0 && o.pullComp) p = lerp(other, p, (w + o.pullComp / 2) / w);
    if (o.shortStitches && k >= 2 && k + 2 <= n && (k >> 1) % 2 === 1) {
      // Inner side of a curve: the rail advances much less than the center line.
      const prev = samples[k - 2];
      const railStep = onA ? s.ia - prev.ia : s.ib - prev.ib;
      const centerStep = (2 * sm.total) / n;
      if (railStep < centerStep * 0.6 && w > 15) p = lerp(other, p, 0.6);
    }
    pts.push(p);
  }
  if (style === 's') return sStitch(pts);
  const out: P[] = [pts[0]];
  for (let i = 1; i < pts.length; i++) out.push(...splitStitch(pts[i - 1], pts[i], o.splitAbove, i));
  return out;
}

/**
 * Merrow edge, as on an overlocked patch: every bite leans forward to the outside, then binds
 * back a third of the way in, so the edge fans and the inside reads as a bound seam.
 */
function merrowStitches(c: Column, sm: Sampler, o: SatinOptions): P[] {
  const loop = dist(c.a[0], c.a[c.a.length - 1]) < 5 && dist(c.b[0], c.b[c.b.length - 1]) < 5;
  const size = (r: P[]) => (loop ? Math.abs(signedArea(r)) : polylineLength(r));
  const aOut = size(c.a) > size(c.b);
  const n = Math.max(2, Math.round(sm.total / Math.max(1, o.density)));
  /** A point across the column: 0 = inside edge, 1 = outside edge. */
  const at = (k: number, t: number): P => {
    const s = sm.at(Math.min(sm.total, (sm.total * k) / n));
    return aOut ? lerp(s.b, s.a, t) : lerp(s.a, s.b, t);
  };
  const w = columnWidth(c) || 1;
  const grow = o.pullComp / 2 / w;
  const out: P[] = [at(0, -grow)];
  for (let k = 0; k < n; k++) {
    const from = out[out.length - 1];
    out.push(...splitStitch(from, at(k + 0.75, 1 + grow), o.splitAbove, k * 2 + 1));
    // Round a corner the inside edge hardly moves: there the bites stop at different depths and
    // are not bound, so the needle does not keep landing in one spot.
    const tight = dist(at(k, 0), at(k + 1, 0)) < Math.max(1, o.density) * 0.6;
    if (!tight) out.push(...splitStitch(out[out.length - 1], at(k + 0.4, 0.33), o.splitAbove, k * 2 + 2));
    out.push(at(k + 1, tight ? [0.45, 0.2, 0.6, 0][k % 4] : -grow));
  }
  return out;
}

/**
 * S-stitch: each pass across the column bends like an S (through two points a third and two
 * thirds of the way, pushed forward and back), for a rope-like satin.
 */
function sStitch(pts: P[]): P[] {
  const out: P[] = [pts[0]];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1];
    const b = pts[i];
    const len = dist(a, b) || 1;
    // forward along the column: from this pass's start to the next pass's start
    const fwd = i + 1 < pts.length ? sub(pts[i + 1], a) : sub(b, pts[i - 2] ?? a);
    const fl = Math.hypot(fwd[0], fwd[1]) || 1;
    const bow = Math.min(len * 0.12, 8);
    const f: P = [(fwd[0] / fl) * bow, (fwd[1] / fl) * bow];
    const p1 = lerp(a, b, 1 / 3);
    const p2 = lerp(a, b, 2 / 3);
    out.push([p1[0] + f[0], p1[1] + f[1]], [p2[0] - f[0], p2[1] - f[1]], b);
  }
  return out;
}

/** Inset copy of a column (for underlay). */
export function insetColumn(c: Column, inset: number): Column {
  const a: P[] = [];
  const b: P[] = [];
  for (let i = 0; i < c.a.length; i++) {
    const w = dist(c.a[i], c.b[i]);
    const f = w > 0 ? Math.min(0.45, inset / w) : 0;
    a.push(lerp(c.a[i], c.b[i], f));
    b.push(lerp(c.b[i], c.a[i], f));
  }
  return { a, b, closed: c.closed };
}

export function centerLine(c: Column): P[] {
  return c.a.map((p, i) => lerp(p, c.b[i], 0.5));
}

/** Zigzag between rails with wide spacing (underlay). */
export function zigzag(c: Column, spacing: number): P[] {
  const sm = sampler(c);
  const n = Math.max(2, Math.round(sm.total / (spacing / 2)));
  const out: P[] = [];
  for (let k = 0; k <= n; k++) {
    const s = sm.at((sm.total * k) / n);
    out.push(k % 2 === 0 ? s.a : s.b);
  }
  return out;
}

export function runAlong(pts: P[], stitchLen: number): P[] {
  return runStitches(pts, false, stitchLen);
}
