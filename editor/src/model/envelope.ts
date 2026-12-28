import { geometryBounds } from '../engine/geom';
import { warpPoint } from '../importers/lettering';
import { circlesToPolygons, mapGeometry } from './transform';
import type { Geometry, Pt, RailGeometry, StitchObject, TextWarp } from './types';

/** Points every `max` (0.1 mm) along each edge, so straight edges can bend. */
function densifyPts(pts: Pt[], closed: boolean, max = 20): Pt[] {
  if (pts.length < 2) return pts;
  const out: Pt[] = [];
  const n = closed ? pts.length : pts.length - 1;
  for (let i = 0; i < n; i++) {
    const a = pts[i];
    const b = pts[(i + 1) % pts.length];
    const k = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / max));
    for (let j = 0; j < k; j++) out.push([a[0] + ((b[0] - a[0]) * j) / k, a[1] + ((b[1] - a[1]) * j) / k]);
  }
  if (!closed) out.push(pts[pts.length - 1]);
  return out;
}

function densifyRail(g: RailGeometry): RailGeometry {
  return g.kind === 'polyline' ? { kind: 'polyline', points: densifyPts(g.points, false) } : g;
}

/** The same shape with extra points on long straight edges (circles become polygons). */
export function densifyGeometry(g0: Geometry): Geometry {
  const g = circlesToPolygons(g0);
  switch (g.kind) {
    case 'polygon':
      return { kind: 'polygon', points: densifyPts(g.points, true), holes: g.holes?.map((h) => densifyPts(h, true)) };
    case 'polyline':
      return { kind: 'polyline', points: densifyPts(g.points, false) };
    case 'compound':
      return { kind: 'compound', parts: g.parts.map((p) => ({ points: densifyPts(p.points, true), holes: p.holes?.map((h) => densifyPts(h, true)) })) };
    case 'satin':
      // Explicit rungs pin the rails; after bending they are worked out again.
      return { kind: 'satin', railA: densifyRail(g.railA), railB: densifyRail(g.railB), rungs: 'auto' };
    default:
      return g;
  }
}

const round = ([x, y]: Pt | [number, number]): Pt => [Math.round(x), Math.round(y)];

function mapObject(o: StitchObject, g: Geometry, f: (p: Pt) => Pt): StitchObject {
  return {
    ...o,
    geometry: mapGeometry(g, f),
    entry: o.entry ? f(o.entry) : o.entry,
    exit: o.exit ? f(o.exit) : o.exit,
    guide: o.guide ? o.guide.map(f) : o.guide,
    carve: o.carve ? o.carve.map((l) => l.map(f)) : o.carve,
    center: o.center ? f(o.center) : o.center,
    // Bent or leaned lettering is no longer plain text (lettering has its own Slant and Warp).
    text: undefined,
    kept: undefined,
  };
}

/**
 * Lean a shape sideways by `deg` (positive leans right, like italics), about its bottom edge
 * so it stays standing where it was.
 */
export function slantObject(o: StitchObject, deg: number): StitchObject {
  const b = geometryBounds(o.geometry);
  if (!b || o.geometry.kind === 'stitches') return o;
  const t = Math.tan((Math.max(-60, Math.min(60, deg)) * Math.PI) / 180);
  const base = b.maxY;
  return mapObject(o, circlesToPolygons(o.geometry), ([x, y]) => round([x - (y - base) * t, y]));
}

/**
 * Bend a shape inside an envelope (the lettering warps, for any object): arch, bulge, wave…
 * `amount` is −100 to 100 percent, as for lettering.
 */
export function envelopeObject(o: StitchObject, warp: TextWarp, amount: number): StitchObject {
  const b = geometryBounds(o.geometry);
  if (!b || o.geometry.kind === 'stitches' || !amount) return o;
  const w = b.maxX - b.minX || 1;
  const h = b.maxY - b.minY || 1;
  const f = ([x, y]: Pt): Pt => {
    // The warps work on text: y is negative above a baseline at the shape's bottom.
    const cx = (b.minX + b.maxX) / 2;
    const [wx, wy] = warpPoint([x - cx, y - b.maxY], (x - b.minX) / w, h, warp, amount);
    return round([wx + cx, wy + b.maxY]);
  };
  return mapObject(o, densifyGeometry(o.geometry), f);
}

/**
 * 3D wrap: the shape bulges as if wrapped round a ball, so its middle grows and its edges
 * crowd together. `amount` 0–100.
 */
export function globeObject(o: StitchObject, amount: number): StitchObject {
  const b = geometryBounds(o.geometry);
  if (!b || o.geometry.kind === 'stitches' || !amount) return o;
  const cx = (b.minX + b.maxX) / 2;
  const cy = (b.minY + b.maxY) / 2;
  const R = Math.hypot(b.maxX - b.minX, b.maxY - b.minY) / 2 || 1;
  const k = Math.max(0, Math.min(100, amount)) / 100;
  const f = ([x, y]: Pt): Pt => {
    const dx = x - cx;
    const dy = y - cy;
    const d = Math.hypot(dx, dy);
    if (d < 1e-6) return [x, y];
    // On a sphere seen from the front a point at angle θ from the middle shows at R·sin θ.
    const g = R * Math.sin(((d / R) * Math.PI) / 2);
    const nd = d + (g - d) * k;
    return round([cx + (dx / d) * nd, cy + (dy / d) * nd]);
  };
  return mapObject(o, densifyGeometry(o.geometry), f);
}

/** Whether a shape has holes that can be filled in. */
export function hasHoles(g: Geometry): boolean {
  if (g.kind === 'polygon') return !!g.holes?.length;
  if (g.kind === 'compound') return g.parts.some((p) => p.holes?.length);
  return false;
}

/** The shape with its holes filled in (the outer edges stay). */
export function fillHoles(o: StitchObject): StitchObject {
  const g = o.geometry;
  if (!hasHoles(g)) return o;
  const geometry: Geometry = g.kind === 'polygon' ? { kind: 'polygon', points: g.points } : g.kind === 'compound' ? { kind: 'compound', parts: g.parts.map((p) => ({ points: p.points })) } : g;
  return { ...o, geometry, text: undefined, kept: undefined };
}
