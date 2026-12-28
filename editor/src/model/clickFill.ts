import { booleanAreas, offsetAreas, strokeAreas } from '../engine/clip';
import { areasOf, boundsOf, pathsOf, pointInArea, unionBounds, geometryBounds, type Area, type P } from '../engine/geom';
import type { Bounds, Geometry, StitchObject } from './types';

type Hoop = { width: number; height: number };

/** Why a click made no fill. */
export type ClickFillMiss = 'open' | 'on-line';

/**
 * Click-to-fill: the area around `p` that the visible objects' outlines and lines close off.
 * Every outline and line counts as a wall `gap` wide, so gaps narrower than that still close.
 * The area reaches the middle of each wall, so the fill meets the lines it was drawn inside.
 * Shapes inside the area become holes. Returns why when the area is open to the hoop edge.
 */
export function regionAt(objects: StitchObject[], p: P, hoop: Hoop, gap = 8): Area | ClickFillMiss {
  const lines: P[][] = [];
  const solid: Area[] = [];
  let b: Bounds | null = { minX: -hoop.width / 2, minY: -hoop.height / 2, maxX: hoop.width / 2, maxY: hoop.height / 2 };
  for (const o of objects) {
    if (!o.visible || o.type === 'stitches') continue;
    b = unionBounds(b, geometryBounds(o.geometry));
    // A satin column is a wall as wide as itself.
    if (o.geometry.kind === 'satin') solid.push(...areasOf(o.geometry));
    for (const path of pathsOf(o.geometry)) lines.push(path.closed ? [...path.points, path.points[0]] : path.points);
  }
  if (!b) return 'open';
  const m = 200;
  const frame: Area = { outer: [[b.minX - m, b.minY - m], [b.maxX + m, b.minY - m], [b.maxX + m, b.maxY + m], [b.minX - m, b.maxY + m]], holes: [] };
  const walls = [...strokeAreas(lines, gap), ...solid];
  const free = walls.length ? booleanAreas([frame], walls, 'difference') : [frame];
  const hit = free.find((a) => pointInArea(p, a));
  if (!hit) return 'on-line';
  const hb = boundsOf(hit.outer);
  if (!hb || hb.minX <= b.minX - m + 1 || hb.maxX >= b.maxX + m - 1 || hb.minY <= b.minY - m + 1 || hb.maxY >= b.maxY + m - 1) return 'open';
  // Grow back to the middle of the walls (mitred, so corners stay sharp).
  const grown = offsetAreas([hit], gap / 2, false);
  return grown.find((a) => pointInArea(p, a)) ?? grown[0] ?? hit;
}

/** The area as geometry (outline and holes, rounded to 0.1 mm). */
export function areaGeometry(a: Area): Geometry {
  const r = (pts: P[]) => pts.map(([x, y]) => [Math.round(x), Math.round(y)] as [number, number]);
  return a.holes.length ? { kind: 'compound', parts: [{ points: r(a.outer), holes: a.holes.map(r) }] } : { kind: 'polygon', points: r(a.outer) };
}
