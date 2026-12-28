import { newId } from '../../model/project';
import type { Pt, StitchObject, StitchType } from '../../model/types';
import { ellipsePolygon } from './canvasMath';
import { KNOT_MAX, KNOT_MIN, KNOT_SIZE } from '../../engine/knots';

const ADV = { underlay: 'inherit' as const, pullComp: 'inherit' as const, tieIn: true, tieOff: true, trimBefore: false, trimAfter: false };

function base(name: string, type: StitchType, thread: string, geometry: StitchObject['geometry']): StitchObject {
  return {
    id: newId('o'),
    name,
    type,
    thread,
    visible: true,
    locked: false,
    geometry,
    params: type === 'tatami' ? { angleDeg: 45 } : type === 'run' ? { stitchLength: 25, repeats: 1 } : {},
    advanced: { ...ADV },
  };
}

export type PathTool = 'pen' | 'run' | 'fill' | 'applique';

/** Finish a clicked path. Closed paths fill (pen/fill/appliqué); open paths become run lines. */
export function objectFromPath(tool: PathTool, pts: Pt[], closed: boolean, thread: string, n: number): StitchObject | null {
  const clean = pts.filter((p, i) => i === 0 || Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) > 2);
  if (tool === 'fill' || tool === 'applique') closed = true;
  if (closed && clean.length < 3) return null;
  if (!closed && clean.length < 2) return null;
  if (tool === 'applique') return { ...base(`Appliqué ${n}`, 'applique', thread, { kind: 'polygon', points: clean }), params: { width: 30 } };
  if (closed) {
    if (tool === 'run') return base(`Run ${n}`, 'run', thread, { kind: 'polygon', points: clean });
    return base(`Fill ${n}`, 'tatami', thread, { kind: 'polygon', points: clean });
  }
  return base(`Run ${n}`, 'run', thread, { kind: 'polyline', points: clean });
}

/** Click-to-fill: a tatami fill of an area found on the canvas. */
export function objectFromArea(geometry: StitchObject['geometry'], thread: string, n: number): StitchObject {
  return base(`Fill ${n}`, 'tatami', thread, geometry);
}

/** Satin tool: clicks alternate left rail, right rail. Needs at least two rungs. */
export function objectFromSatinClicks(clicks: Pt[], thread: string, n: number): StitchObject | null {
  const pairs = Math.floor(clicks.length / 2);
  if (pairs < 2) return null;
  const a: Pt[] = [];
  const b: Pt[] = [];
  for (let i = 0; i < pairs; i++) {
    a.push(clicks[2 * i]);
    b.push(clicks[2 * i + 1]);
  }
  return {
    ...base(`Satin ${n}`, 'satin', thread, { kind: 'satin', railA: { kind: 'polyline', points: a }, railB: { kind: 'polyline', points: b }, rungs: 'auto' }),
    params: { shortStitches: true, splitAbove: 80 },
  };
}

export type ShapeKind = 'rect' | 'ellipse' | 'eyelet' | 'buttonhole' | 'knot';

export function objectFromShape(kind: ShapeKind, a: Pt, b: Pt, thread: string, n: number): StitchObject | null {
  const minX = Math.min(a[0], b[0]);
  const maxX = Math.max(a[0], b[0]);
  const minY = Math.min(a[1], b[1]);
  const maxY = Math.max(a[1], b[1]);
  if (kind === 'knot') return knot(a, b, thread, n);
  if (maxX - minX < 10 || maxY - minY < 10) return null;
  if (kind === 'eyelet') return eyelet((minX + maxX) / 2, (minY + maxY) / 2, Math.min(maxX - minX, maxY - minY) / 2, thread, n);
  if (kind === 'buttonhole') return buttonhole(minX, minY, maxX, maxY, thread, n);
  if (kind === 'ellipse') {
    const rx = (maxX - minX) / 2;
    const ry = (maxY - minY) / 2;
    const cx = Math.round(minX + rx);
    const cy = Math.round(minY + ry);
    if (Math.abs(rx - ry) < 1) return base(`Circle ${n}`, 'tatami', thread, { kind: 'circle', cx, cy, r: Math.round(rx) });
    return base(`Ellipse ${n}`, 'tatami', thread, { kind: 'polygon', points: ellipsePolygon(cx, cy, rx, ry) });
  }
  const r = (v: number) => Math.round(v);
  return base(`Rectangle ${n}`, 'tatami', thread, {
    kind: 'polygon',
    points: [[r(minX), r(minY)], [r(maxX), r(minY)], [r(maxX), r(maxY)], [r(minX), r(maxY)]],
  });
}

/**
 * An eyelet: a satin ring round a hole, sewn over an edge run (its underlay). Cut the hole
 * open after sewing. `r` is the outer radius.
 */
export function eyelet(cx: number, cy: number, r: number, thread: string, n: number): StitchObject {
  const outer = Math.max(25, Math.round(r));
  const ring = Math.max(12, Math.round(outer * 0.3));
  const inner = Math.max(8, outer - ring);
  const o = base(`Eyelet ${n}`, 'satin', thread, {
    kind: 'satin',
    railA: { kind: 'circle', cx: Math.round(cx), cy: Math.round(cy), r: inner },
    railB: { kind: 'circle', cx: Math.round(cx), cy: Math.round(cy), r: outer },
    rungs: 'auto',
  });
  return { ...o, params: { ...o.params, density: 3 }, advanced: { ...o.advanced, underlay: 'edge-run' } };
}

/** One French knot: a click makes the usual size, a drag makes it as big as the box. */
export function knot(a: Pt, b: Pt, thread: string, n: number): StitchObject {
  const box = Math.min(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
  const size = box < 10 ? KNOT_SIZE : Math.round(Math.max(KNOT_MIN, Math.min(KNOT_MAX, box)));
  const [cx, cy] = [Math.round((a[0] + b[0]) / 2), Math.round((a[1] + b[1]) / 2)];
  // A line shorter than the knot sews one knot, in its middle (engine/knots.ts lineKnots).
  const o = base(`French knot ${n}`, 'run', thread, { kind: 'polyline', points: [[cx - 2, cy], [cx + 2, cy]] });
  return { ...o, params: { runStyle: 'knot', styleWidth: size } };
}

/**
 * A buttonhole in the box: two satin bars either side of the slit and a bar tack across each
 * end. The slit (0.8 mm) is cut open after sewing. A box taller than wide runs up and down.
 */
export function buttonhole(minX: number, minY: number, maxX: number, maxY: number, thread: string, n: number): StitchObject {
  const r = (v: number) => Math.round(v);
  const along = maxX - minX >= maxY - minY;
  const L = along ? maxX - minX : maxY - minY;
  const W = Math.max(30, Math.min(80, along ? maxY - minY : maxX - minX));
  const slit = 8;
  const bar = (W - slit) / 2;
  const tack = Math.max(15, Math.min(25, L * 0.12));
  const c = along ? (minY + maxY) / 2 : (minX + maxX) / 2;
  const s0 = along ? minX : minY;
  // In "along" coordinates: u along the slit, v across it.
  const rect = (u0: number, u1: number, v0: number, v1: number) => {
    const pts: [number, number][] = [[u0, v0], [u1, v0], [u1, v1], [u0, v1]];
    return { points: pts.map(([u, v]) => (along ? [r(u), r(v)] : [r(v), r(u)]) as Pt) };
  };
  const parts = [
    rect(s0 + tack, s0 + L - tack, c - W / 2, c - W / 2 + bar),
    rect(s0 + tack, s0 + L - tack, c + W / 2 - bar, c + W / 2),
    rect(s0, s0 + tack, c - W / 2, c + W / 2),
    rect(s0 + L - tack, s0 + L, c - W / 2, c + W / 2),
  ];
  const o = base(`Buttonhole ${n}`, 'satin', thread, { kind: 'compound', parts });
  return { ...o, params: { ...o.params, density: 2.5, partOrder: 'ltr' }, advanced: { ...o.advanced, underlay: 'center-run' } };
}

/** Snap to 45° increments relative to the previous point (Shift while drawing). */
export function snap45(prev: Pt, p: Pt): Pt {
  const dx = p[0] - prev[0];
  const dy = p[1] - prev[1];
  const a = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * (Math.PI / 4);
  const d = Math.hypot(dx, dy);
  return [Math.round(prev[0] + Math.cos(a) * d), Math.round(prev[1] + Math.sin(a) * d)];
}

/** Square/circle constraint for shapes (Shift). */
export function constrainSquare(a: Pt, b: Pt): Pt {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const m = Math.max(Math.abs(dx), Math.abs(dy));
  return [a[0] + Math.sign(dx || 1) * m, a[1] + Math.sign(dy || 1) * m];
}

/**
 * Freehand strokes: drop points that stray less than `tol` from the straight line between
 * kept points (Ramer–Douglas–Peucker), so a drag becomes a clean, editable outline.
 */
export function simplifyPath(pts: Pt[], tol: number): Pt[] {
  if (pts.length < 3) return pts.slice();
  const keep = new Uint8Array(pts.length);
  keep[0] = keep[pts.length - 1] = 1;
  const stack: [number, number][] = [[0, pts.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop()!;
    const [ax, ay] = pts[a];
    const [bx, by] = pts[b];
    const dx = bx - ax;
    const dy = by - ay;
    const len = Math.hypot(dx, dy);
    let far = -1;
    let fd = tol;
    for (let i = a + 1; i < b; i++) {
      const [px, py] = pts[i];
      const d = len ? Math.abs(dy * px - dx * py + bx * ay - by * ax) / len : Math.hypot(px - ax, py - ay);
      if (d > fd) {
        fd = d;
        far = i;
      }
    }
    if (far >= 0) {
      keep[far] = 1;
      stack.push([a, far], [far, b]);
    }
  }
  return pts.filter((_, i) => keep[i]);
}
