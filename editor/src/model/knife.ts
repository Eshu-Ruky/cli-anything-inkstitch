import { areaOfAreas, booleanAreas, clipLines, normalizeAreas } from '../engine/clip';
import { areasOf, pathsOf, railPoints, type Area, type P } from '../engine/geom';
import { newId } from './project';
import type { Geometry, Pt, RailGeometry, StitchObject } from './types';

/**
 * Knife tool: a straight line drawn across an object cuts it in two.
 *
 * Filled shapes (fills, lettering, appliqué, closed outlines) are cut along the line where it
 * actually passes, so a line that stops halfway into a shape leaves it whole. The pieces are
 * then sorted by which side of the line they lie on: everything on one side becomes the first
 * object, everything on the other side the second. Lines (run stitches, single-path satins) are
 * cut where the knife crosses them, one object per piece. Satin columns are cut across both rails.
 */

/** Half the width of the cut (0.1 mm). Small enough that the pieces meet once rounded. */
const KERF = 0.05;
/** Pieces smaller than this (0.1 mm squared, so 0.05 mm²) are slivers from grazing a corner. */
const MIN_PIECE = 5;

const toPts = (pts: P[]): Pt[] => pts.map(([x, y]) => [Math.round(x), Math.round(y)]);
const cross = (a: P, b: P, c: P) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);

/** Where segment pq crosses segment ab: the fraction along pq, or null. */
function hit(p: P, q: P, a: P, b: P): { t: number; at: P } | null {
  const rx = q[0] - p[0];
  const ry = q[1] - p[1];
  const sx = b[0] - a[0];
  const sy = b[1] - a[1];
  const den = rx * sy - ry * sx;
  if (Math.abs(den) < 1e-9) return null;
  const t = ((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / den;
  const u = ((a[0] - p[0]) * ry - (a[1] - p[1]) * rx) / den;
  // A little slack so a crossing exactly on a corner is found on one side of it or the other.
  const e = 1e-9;
  if (t < -e || t > 1 + e || u < -e || u > 1 + e) return null;
  return { t, at: [p[0] + rx * Math.min(1, t), p[1] + ry * Math.min(1, t)] };
}

/** Cut an open path everywhere the knife crosses it. */
export function cutPolyline(points: Pt[], a: P, b: P): Pt[][] {
  const pieces: P[][] = [];
  let cur: P[] = [points[0]];
  for (let i = 1; i < points.length; i++) {
    const p = points[i - 1] as P;
    const q = points[i] as P;
    const h = hit(p, q, a, b);
    if (h && h.t > 1e-6) {
      cur.push(h.at);
      pieces.push(cur);
      cur = [h.at];
    }
    cur.push(q);
  }
  pieces.push(cur);
  const long = (l: P[]) => l.length >= 2 && l.some((p, i) => i > 0 && Math.hypot(p[0] - l[i - 1][0], p[1] - l[i - 1][1]) > 0.5);
  return pieces.filter(long).map(toPts);
}

/** Cut a closed outline where the knife crosses it: the arcs between the crossings (null under two). */
export function cutRing(points: P[], a: P, b: P): Pt[][] | null {
  if (points.length < 3) return null;
  // Start the walk at a point off the line, so a crossing exactly on the start point isn't lost.
  const k = Math.max(0, points.findIndex((p) => Math.abs(cross(a, b, p)) > 1e-6));
  const ring = [...points.slice(k), ...points.slice(0, k)];
  const pieces = cutPolyline([...ring, ring[0]] as Pt[], a, b);
  if (pieces.length < 3) return null;
  // The path started at an arbitrary point: join the last piece to the first.
  const [first, ...rest] = pieces;
  const last = rest.pop()!;
  return [[...last, ...first.slice(1)], ...rest];
}

const ringArea = (pts: P[]) => {
  let s = 0;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) s += pts[j][0] * pts[i][1] - pts[i][0] * pts[j][1];
  return s / 2;
};
function centroid(pts: P[]): P {
  const A = ringArea(pts);
  if (Math.abs(A) < 1e-9) {
    const n = pts.length || 1;
    return [pts.reduce((s, p) => s + p[0], 0) / n, pts.reduce((s, p) => s + p[1], 0) / n];
  }
  let cx = 0;
  let cy = 0;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const f = pts[j][0] * pts[i][1] - pts[i][0] * pts[j][1];
    cx += (pts[j][0] + pts[i][0]) * f;
    cy += (pts[j][1] + pts[i][1]) * f;
  }
  return [cx / (6 * A), cy / (6 * A)];
}

/** Cut filled areas along the knife. Returns the two sides, or null when nothing was cut. */
export function cutAreas(areas: Area[], a: P, b: P): [Area[], Area[]] | null {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (len < 1) return null;
  const before = normalizeAreas(areas);
  if (!before.length) return null;
  // A hair-thin strip along the line: what it splits into separate pieces is what the knife cut.
  const nx = (-(b[1] - a[1]) / len) * KERF;
  const ny = ((b[0] - a[0]) / len) * KERF;
  const strip: Area = { outer: [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]], holes: [] };
  const pieces = booleanAreas(before, [strip], 'difference').filter((p) => areaOfAreas([p]) >= MIN_PIECE);
  if (pieces.length <= before.filter((p) => areaOfAreas([p]) >= MIN_PIECE).length) return null;
  const left: Area[] = [];
  const right: Area[] = [];
  for (const p of pieces) (cross(a, b, centroid(p.outer)) < 0 ? left : right).push(p);
  if (!left.length || !right.length) {
    // An odd shape whose pieces all lean one way: keep the largest piece apart from the rest.
    const all = [...left, ...right].sort((x, y) => areaOfAreas([y]) - areaOfAreas([x]));
    return [[all[0]], all.slice(1)];
  }
  return [left, right];
}

const compound = (areas: Area[]): Geometry => ({
  kind: 'compound',
  parts: areas.map((p) => ({ points: toPts(p.outer), holes: p.holes.map(toPts) })),
});

const middle = (pts: Pt[]): P => {
  const m = pts[Math.floor(pts.length / 2)];
  return pts.length % 2 ? (m as P) : [(m[0] + pts[pts.length / 2 - 1][0]) / 2, (m[1] + pts[pts.length / 2 - 1][1]) / 2];
};
const sideOf = (a: P, b: P, pts: Pt[]) => Math.sign(cross(a, b, middle(pts)));

/** A satin ring (two circle rails) cut right across: two curved columns. */
function cutSatinRing(g: Extract<Geometry, { kind: 'satin' }>, a: P, b: P): Geometry[] | null {
  const ringA = railPoints(g.railA);
  const ringB = railPoints(g.railB);
  if (!ringA.closed || !ringB.closed) return null;
  const arcsA = cutRing(ringA.points, a, b);
  const arcsB = cutRing(ringB.points, a, b);
  if (!arcsA || !arcsB || arcsA.length !== 2 || arcsB.length !== 2) return null;
  const out: Geometry[] = [];
  for (const arc of arcsA) {
    const side = sideOf(a, b, arc);
    const partner = arcsB.find((x) => sideOf(a, b, x) === side);
    if (!partner) return null;
    const rungs = g.rungs === 'auto' ? 'auto' : g.rungs.filter(([p, q]) => Math.sign(cross(a, b, [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2])) === side);
    out.push({ kind: 'satin', railA: { kind: 'polyline', points: arc }, railB: { kind: 'polyline', points: partner }, rungs: rungs.length ? rungs : 'auto' });
  }
  return out;
}

/** Split a satin column's two rails where the knife crosses both. */
function cutSatin(g: Extract<Geometry, { kind: 'satin' }>, a: P, b: P): Geometry[] | null {
  if (g.railA.kind !== 'polyline' || g.railB.kind !== 'polyline') return cutSatinRing(g, a, b);
  const first = (r: Pt[]) => {
    for (let i = 1; i < r.length; i++) {
      const h = hit(r[i - 1] as P, r[i] as P, a, b);
      if (h) return { i, at: toPts([h.at])[0] };
    }
    return null;
  };
  const A = g.railA.points;
  const B = g.railB.points;
  const ha = first(A);
  const hb = first(B);
  if (!ha || !hb) return null;
  const rail = (pts: Pt[]): RailGeometry => ({ kind: 'polyline', points: pts });
  const cutRung: [Pt, Pt] = [ha.at, hb.at];
  const rungsOn = (side: number): 'auto' | [Pt, Pt][] => {
    if (g.rungs === 'auto') return 'auto';
    const kept = g.rungs.filter(([p, q]) => Math.sign(cross(a, b, [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2])) === side);
    return side < 0 ? [...kept, cutRung] : [cutRung, ...kept];
  };
  const startSide = Math.sign(cross(a, b, A[0] as P)) || -1;
  const one: Geometry = { kind: 'satin', railA: rail([...A.slice(0, ha.i), ha.at]), railB: rail([...B.slice(0, hb.i), hb.at]), rungs: rungsOn(startSide) };
  const two: Geometry = { kind: 'satin', railA: rail([ha.at, ...A.slice(ha.i)]), railB: rail([hb.at, ...B.slice(hb.i)]), rungs: rungsOn(-startSide) };
  return [one, two];
}

/** The geometries an object is cut into, or null when the knife misses it. */
export function cutGeometry(g: Geometry, a: P, b: P): Geometry[] | null {
  switch (g.kind) {
    case 'polyline': {
      const pieces = cutPolyline(g.points, a, b);
      return pieces.length >= 2 ? pieces.map((points) => ({ kind: 'polyline', points })) : null;
    }
    case 'satin':
      return cutSatin(g, a, b);
    case 'stitches':
      return null;
    default: {
      const sides = cutAreas(areasOf(g), a, b);
      return sides ? sides.map(compound) : null;
    }
  }
}

/** A run sewn around a single closed outline is a line: cutting it gives open lines, not shapes. */
function cutRunOutline(g: Geometry, a: P, b: P): Geometry[] | null {
  const areas = areasOf(g);
  if (areas.length !== 1 || areas[0].holes.length) return null;
  const arcs = cutRing(areas[0].outer, a, b);
  return arcs ? arcs.map((points) => ({ kind: 'polyline', points })) : null;
}

/** Does the knife line touch this object at all? */
export function knifeTouches(o: StitchObject, a: P, b: P): boolean {
  const g = o.geometry;
  if (g.kind === 'polyline') return cutPolyline(g.points, a, b).length >= 2;
  if (g.kind === 'satin') {
    const rails = [railPoints(g.railA), railPoints(g.railB)];
    const crosses = rails.some((r) => cutPolyline((r.closed ? [...r.points, r.points[0]] : r.points) as Pt[], a, b).length >= 2);
    return crosses || clipLines([[a, b]], areasOf(g)).length > 0;
  }
  // A run around an outline is touched where the knife crosses the outline.
  if (o.type === 'run') return pathsOf(g).some((p) => cutPolyline((p.closed ? [...p.points, p.points[0]] : p.points) as Pt[], a, b).length >= 2);
  const areas = areasOf(g);
  return areas.length > 0 && clipLines([[a, b]], areas).length > 0;
}

/** Cut one object. Returns its pieces (two or more), or null when the knife doesn't cut it. */
export function knifeObject(o: StitchObject, a: P, b: P): StitchObject[] | null {
  if (o.locked || !o.visible || o.geometry.kind === 'stitches') return null;
  const outline = o.type === 'run' && o.geometry.kind !== 'polyline' && o.geometry.kind !== 'satin';
  const parts = outline && areasOf(o.geometry).length === 1 && !areasOf(o.geometry)[0].holes.length ? cutRunOutline(o.geometry, a, b) : cutGeometry(o.geometry, a, b);
  if (!parts || parts.length < 2) return null;
  return parts.map((geometry, i) => ({
    ...o,
    id: newId('o'),
    name: `${o.name} (${i + 1})`,
    geometry,
    // Lettering becomes plain shapes once cut; kept stitches and sew points belonged to the whole.
    text: undefined,
    kept: undefined,
    entry: undefined,
    exit: undefined,
  }));
}
