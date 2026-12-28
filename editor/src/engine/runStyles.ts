import { add, dist, lerp, norm, scale, sub, type P } from './geom';
import type { RunStyle } from '../model/types';
import { motifAlong, motifFor } from './motifs';
import { beanStitches, runStitches } from './run';

export type { RunStyle } from '../model/types';

const perp = (a: P, b: P): P => {
  const d = norm(sub(b, a));
  return [-d[1], d[0]];
};

/** Points every `step` along a path (the run stitch positions). */
function samples(points: P[], closed: boolean, step: number, startNear: P | null): P[] {
  return runStitches(points, closed, step, startNear);
}

/**
 * Stem stitch: overlapping slanted stitches. Each stitch reaches forward two steps on one side
 * of the line and comes back one step on the other, like a rope.
 */
export function stemStitches(points: P[], closed: boolean, len: number, width: number, startNear: P | null): P[] {
  const s = samples(points, closed, Math.max(5, len / 2), startNear);
  if (s.length < 3) return s;
  const w = width / 2;
  const out: P[] = [s[0]];
  for (let i = 0; i + 2 < s.length; i++) {
    const n = perp(s[i], s[i + 2]);
    out.push(add(s[i + 2], scale(n, w)));
    out.push(add(s[i + 1], scale(n, -w)));
  }
  out.push(s[s.length - 1]);
  return out;
}

/** Chain stitch: a row of linked loops along the line. */
export function chainStitches(points: P[], closed: boolean, len: number, width: number, startNear: P | null): P[] {
  const s = samples(points, closed, Math.max(10, len), startNear);
  if (s.length < 2) return s;
  const w = width / 2;
  const out: P[] = [s[0]];
  for (let i = 0; i + 1 < s.length; i++) {
    const a = s[i];
    const b = s[i + 1];
    const n = perp(a, b);
    const mid = lerp(a, b, 0.55);
    out.push(add(mid, scale(n, w)), b, add(mid, scale(n, -w)), lerp(a, b, 0.15), b);
  }
  return out;
}

/** Candlewicking: a run with a small knot every `spacing`. */
export function candlewickStitches(points: P[], closed: boolean, len: number, size: number, spacing: number, startNear: P | null): P[] {
  const run = samples(points, closed, Math.max(5, len), startNear);
  if (run.length < 2) return run;
  const out: P[] = [run[0]];
  // Knot stitches stay at least 1 mm long so they do not trip short-stitch problems.
  const r = Math.max(10, size / 2);
  let since = spacing; // knot at the start
  for (let i = 0; i < run.length; i++) {
    const p = run[i];
    if (i > 0) {
      since += dist(run[i - 1], p);
      out.push(p);
    }
    if (since >= spacing) {
      since = 0;
      // Two passes of a four-point star, ending back on the line.
      for (let k = 0; k < 2; k++) {
        for (let j = 0; j < 4; j++) {
          const t = ((j * 2 + k) * Math.PI) / 4;
          out.push([p[0] + r * Math.cos(t), p[1] + r * Math.sin(t)], p);
        }
      }
    }
  }
  return out;
}

/**
 * Backstitch: each stitch reaches two steps forward and comes back one, so every step is
 * covered by overlapping stitches, like hand backstitching: a bold, slightly corded line.
 */
export function backStitches(points: P[], closed: boolean, len: number, startNear: P | null): P[] {
  const s = samples(points, closed, Math.max(10, len / 2), startNear);
  if (s.length < 3) return s;
  const out: P[] = [s[0]];
  for (let i = 0; i + 2 < s.length; i++) out.push(s[i + 2], s[i + 1]);
  out.push(s[s.length - 1]);
  return out;
}

/**
 * Hand stitch: the look of stitches sewn by hand. Each visible stitch is sewn three times (bold)
 * and varies a little in length and line; the needle then crosses the gap in tiny stitches of
 * about 0.5 mm that sink into the fabric (as Wilcom's hand stitch does), so only the dashes show.
 * The variation is fixed per object, not random each time.
 */
/** Longest travel stitch in a hand-stitch gap (0.1 mm). */
export const HAND_GAP_STITCH = 5;

export function handStitches(points: P[], closed: boolean, len: number, startNear: P | null): P[] {
  const fine = samples(points, closed, 5, startNear);
  if (fine.length < 2) return fine;
  // Cumulative length along the fine samples.
  const S = [0];
  for (let i = 1; i < fine.length; i++) S.push(S[i - 1] + dist(fine[i - 1], fine[i]));
  const total = S[S.length - 1];
  const at = (d: number): P => {
    let i = 1;
    while (i < S.length - 1 && S[i] < d) i++;
    const t = (d - S[i - 1]) / (S[i] - S[i - 1] || 1);
    return lerp(fine[i - 1], fine[i], Math.max(0, Math.min(1, t)));
  };
  let seed = 7;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647 - 0.5;
  };
  const stitch = Math.max(15, len);
  const gap = Math.max(10, stitch * 0.55);
  const out: P[] = [fine[0]];
  let d = 0;
  while (d < total - 0.5) {
    let l = Math.min(total - d, stitch * (1 + 0.3 * rnd()));
    const g = gap * (1 + 0.3 * rnd());
    // Too little left for another gap and stitch: this stitch runs to the end.
    if (total - d - l < g + 15) l = total - d;
    const a = at(d);
    const b0 = at(d + l);
    const n = perp(a, b0);
    const end = d + l >= total - 0.5;
    const b = end ? b0 : add(b0, scale(n, 2.5 * rnd()));
    out.push(b, a, b);
    d += l;
    if (end) break;
    // The gap, in tiny stitches that sink into the fabric.
    const n2 = Math.max(1, Math.ceil(g / HAND_GAP_STITCH));
    for (let k = 1; k <= n2; k++) out.push(at(d + (g * k) / n2));
    d += g;
  }
  return out;
}

/**
 * E stitch (blanket / buttonhole edge) and V stitch: prongs to one side of the line, used to
 * edge appliqué. E prongs stand square to the line; V prongs lean forward and back in turn.
 */
export function prongStitches(points: P[], closed: boolean, len: number, width: number, kind: 'e' | 'v', startNear: P | null): P[] {
  const s = samples(points, closed, Math.max(10, len), startNear);
  if (s.length < 2) return s;
  const out: P[] = [s[0]];
  for (let i = 0; i < s.length; i++) {
    const p = s[i];
    const a = s[Math.max(0, i - 1)];
    const b = s[Math.min(s.length - 1, i + 1)];
    const n = perp(a, b);
    if (i > 0) out.push(p);
    if (kind === 'e') {
      out.push(add(p, scale(n, width)), p);
    } else if (i + 1 < s.length) {
      // V: out to the side halfway to the next point, then down to it.
      out.push(add(lerp(p, s[i + 1], 0.5), scale(n, width)));
    }
  }
  return out;
}

/**
 * Couching: a zigzag that straddles the line to hold down a cord or yarn laid along it. The
 * stitches cross the line every `len`, reaching `width` / 2 to each side.
 */
export function couchStitches(points: P[], closed: boolean, len: number, width: number, startNear: P | null): P[] {
  const s = samples(points, closed, Math.max(10, len / 2), startNear);
  if (s.length < 2) return s;
  const out: P[] = [s[0]];
  for (let i = 1; i < s.length; i++) {
    const n = perp(s[i - 1], s[Math.min(s.length - 1, i + 1)]);
    out.push(add(s[i], scale(n, ((i % 2 ? 1 : -1) * width) / 2)));
  }
  out.push(s[s.length - 1]);
  return out;
}

/**
 * Rope: two or three strands that wind round each other along the line, `width` across. One
 * thread sews all of them: round a closed line again for each strand, or there and back on an
 * open one. The twists fit the line a whole number of times, so the strands meet at the ends.
 */
export function ropeStitches(points: P[], closed: boolean, len: number, width: number, strands: 2 | 3, startNear: P | null): P[] {
  const fine = samples(points, closed, 2, startNear);
  if (fine.length < 2) return fine;
  const S = [0];
  for (let i = 1; i < fine.length; i++) S.push(S[i - 1] + dist(fine[i - 1], fine[i]));
  const total = S[S.length - 1];
  const twists = Math.max(1, Math.round(total / Math.max(16, width * 2.6)));
  const perTwist = Math.max(6, Math.ceil(total / twists / Math.max(8, len)));
  const n = twists * perTwist;
  const out: P[] = [];
  for (let k = 0; k < strands; k++) {
    const strand: P[] = [];
    let i = 1;
    for (let j = 0; j <= n; j++) {
      const d = (total * j) / n;
      while (i < S.length - 1 && S[i] < d) i++;
      const p = lerp(fine[i - 1], fine[i], Math.max(0, Math.min(1, (d - S[i - 1]) / (S[i] - S[i - 1] || 1))));
      // Across the line, from points a little apart so a corner turns smoothly.
      const across = perp(fine[Math.max(0, i - 3)], fine[Math.min(fine.length - 1, i + 2)]);
      strand.push(add(p, scale(across, (width / 2) * Math.sin(2 * Math.PI * (j / perTwist + k / strands)))));
    }
    out.push(...(!closed && k % 2 ? strand.reverse() : strand));
  }
  return out;
}

export interface RunStyleOptions {
  style: RunStyle;
  stitchLength: number;
  width: number;
  knotSpacing: number;
  motif?: string;
  motifSize?: number;
  ownMotif?: { pts: [number, number][]; aspect: number };
}

/** Stitch one path in the given run style. */
export function styledRun(points: P[], closed: boolean, o: RunStyleOptions, startNear: P | null): P[] {
  switch (o.style) {
    // 'knot' and 'cut' are separate pieces, not one line: see generateObject.
    case 'stem':
      return stemStitches(points, closed, o.stitchLength, o.width, startNear);
    case 'chain':
      return chainStitches(points, closed, o.stitchLength, o.width, startNear);
    case 'candlewick':
      return candlewickStitches(points, closed, o.stitchLength, o.width, o.knotSpacing, startNear);
    case 'e':
    case 'v':
      return prongStitches(points, closed, o.stitchLength, o.width, o.style, startNear);
    case 'motif': {
      const m = motifFor(o.motif, o.ownMotif);
      const w = Math.max(20, o.motifSize ?? 60);
      return runStitches(motifAlong(points, closed, m, w, w * m.aspect), false, Math.min(o.stitchLength, 20), startNear);
    }
    case 'back':
      return backStitches(points, closed, o.stitchLength, startNear);
    case 'couch':
      return couchStitches(points, closed, o.stitchLength, o.width, startNear);
    case 'rope2':
    case 'rope3':
      return ropeStitches(points, closed, o.stitchLength, o.width, o.style === 'rope2' ? 2 : 3, startNear);
    case 'hand':
      return handStitches(points, closed, o.stitchLength, startNear);
    case 'triple':
      return beanStitches(runStitches(points, closed, o.stitchLength, startNear), 3);
    default:
      return runStitches(points, closed, o.stitchLength, startNear);
  }
}
