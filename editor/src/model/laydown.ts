/**
 * Laydown (Hatch "Knockdown"/laydown object): a light open mesh sewn first under the whole
 * design, so the loops of towels, fleece and velvet lie flat and don't poke through. It is
 * its own object, so it also works under an opened stitch file, and can be moved, recoloured
 * or deleted like any other.
 */
import { CMD } from './types';
import { normalizeAreas, offsetAreas, strokeAreas } from '../engine/clip';
import { areasOf, pathsOf, type Area, type P } from '../engine/geom';
import type { Pt, StitchObject } from './types';

/** How far the laydown reaches past the design (0.1 mm). */
export const LAYDOWN_MARGIN = 15;
/** Gaps narrower than about twice this (0.1 mm) between parts are bridged, like between letters. */
const BRIDGE = 30;

/** Everything the design covers, as areas. */
export function coverage(objects: StitchObject[]): Area[] {
  const areas: Area[] = [];
  for (const o of objects) {
    if (!o.visible) continue;
    const g = o.geometry;
    if (g.kind === 'stitches') {
      const lines: P[][] = [];
      let cur: P[] = [];
      for (let i = 0; i + 2 < g.data.length; i += 3) {
        const c = g.data[i + 2];
        if (c === CMD.STITCH) cur.push([g.data[i], g.data[i + 1]]);
        else {
          if (cur.length > 1) lines.push(cur);
          cur = c === CMD.JUMP ? [[g.data[i], g.data[i + 1]]] : [];
        }
      }
      if (cur.length > 1) lines.push(cur);
      areas.push(...strokeAreas(lines, 20));
      continue;
    }
    const closed = areasOf(g);
    if (closed.length) areas.push(...closed);
    else areas.push(...strokeAreas(pathsOf(g).map((p) => (p.closed ? [...p.points, p.points[0]] : p.points)), Math.max(20, o.params.width ?? 20)));
  }
  return areas.length ? normalizeAreas(areas, 'nonzero') : [];
}

/** The laydown shape: the design's coverage, gaps between parts bridged, plus a margin. */
export function laydownArea(objects: StitchObject[]): Area[] {
  const cov = coverage(objects);
  if (!cov.length) return [];
  // Close small gaps (grow, then shrink back), then reach past the edge by the margin.
  const closed = offsetAreas(offsetAreas(cov, BRIDGE), -BRIDGE);
  return offsetAreas(closed, LAYDOWN_MARGIN).map((a) => ({ outer: a.outer, holes: a.holes.filter((h) => Math.abs(ringArea(h)) > 400) }));
}

function ringArea(pts: P[]): number {
  let a = 0;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) a += pts[j][0] * pts[i][1] - pts[i][0] * pts[j][1];
  return a / 2;
}

const round = (pts: P[]): Pt[] => pts.map(([x, y]) => [Math.round(x), Math.round(y)] as Pt);

/** A laydown object under `objects` in `thread`, or null when they cover nothing. */
export function laydownObject(objects: StitchObject[], thread: string, id: string): StitchObject | null {
  const areas = laydownArea(objects);
  if (!areas.length) return null;
  return {
    id,
    name: 'Laydown',
    type: 'tatami',
    thread,
    visible: true,
    locked: false,
    geometry: { kind: 'compound', parts: areas.map((a) => ({ points: round(a.outer), holes: a.holes.map(round) })) },
    // An open cross-hatch at 2.5 mm: flattens the pile without stiffening the towel.
    params: { fillPattern: 'cross', patternSpacing: 25, angleDeg: 45, stitchLength: 40 },
    advanced: { underlay: 'none', pullComp: 0, tieIn: true, tieOff: true, trimBefore: false, trimAfter: true },
  };
}
