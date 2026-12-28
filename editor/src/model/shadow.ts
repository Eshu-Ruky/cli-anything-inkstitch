/**
 * Drop shadow (Ruky, 2026-12-24): a copy of the chosen shapes moved down and to
 * the side, in a darker thread, sewn first so it sits behind them.
 *
 * Like a digitizer would, the part hidden under the shapes is cut away so the
 * shadow doesn't sew a second layer under them; it still tucks 0.4 mm under
 * their edges so no fabric shows between the two.
 */
import { booleanAreas, offsetAreas } from '../engine/clip';
import { areasOf, type Area } from '../engine/geom';
import type { Pt, StitchObject } from './types';

/** How far the shadow tucks under the shapes in front of it (0.1 mm). */
export const SHADOW_TUCK = 4;
/** Offset where a narrow shadow edge stops being sewn as satin (0.1 mm). Wider sews as tatami. */
const SATIN_UP_TO = 40;

export type ShadowDirection = 'down-right' | 'down-left' | 'up-right' | 'up-left';

export function shadowDelta(direction: ShadowDirection, distance: number): [number, number] {
  const sx = direction.endsWith('right') ? 1 : -1;
  const sy = direction.startsWith('down') ? 1 : -1;
  return [sx * distance, sy * distance];
}

const move = (areas: Area[], dx: number, dy: number): Area[] =>
  areas.map((a) => ({
    outer: a.outer.map(([x, y]) => [x + dx, y + dy] as [number, number]),
    holes: a.holes.map((h) => h.map(([x, y]) => [x + dx, y + dy] as [number, number])),
  }));

/**
 * The visible shadow of `objects`, offset by `distance` (0.1 mm) in `direction`.
 * Returns null when nothing would show (no closed shapes, or a zero offset).
 */
export function shadowOf(
  objects: StitchObject[],
  opts: { direction: ShadowDirection; distance: number; thread: string; id: string },
): StitchObject | null {
  const areas = objects.flatMap((o) => areasOf(o.geometry));
  if (!areas.length || opts.distance <= 0) return null;
  const [dx, dy] = shadowDelta(opts.direction, opts.distance);
  const front = offsetAreas(areas, -SHADOW_TUCK);
  const visible = booleanAreas(move(areas, dx, dy), front, 'difference').filter((a) => a.outer.length >= 3);
  if (!visible.length) return null;
  const toPts = (pts: [number, number][]): Pt[] => pts.map(([x, y]) => [Math.round(x), Math.round(y)]);
  const first = objects[0];
  const satin = opts.distance + SHADOW_TUCK <= SATIN_UP_TO;
  return {
    id: opts.id,
    name: objects.length === 1 ? `${first.name} shadow` : 'Shadow',
    type: satin ? 'satin' : 'tatami',
    thread: opts.thread,
    visible: true,
    locked: false,
    geometry: { kind: 'compound', parts: visible.map((a) => ({ points: toPts(a.outer), holes: a.holes.map(toPts) })) },
    params: satin ? { shortStitches: true, splitAbove: 70 } : {},
    advanced: { tieIn: true, tieOff: true },
  };
}
