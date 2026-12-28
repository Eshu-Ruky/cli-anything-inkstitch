/**
 * The raised look of 3D puff in the realistic view. Foam makes a satin column round, so each
 * stitch, which crosses the column, slopes down at both ends: the end towards the light is
 * bright and the other one is dark.
 */
import { CMD, type StitchPlan } from '../model/types';

/** Strengths a slope is drawn in: more facing to or from the light is a higher step. */
export const PUFF_STEPS = 3;
/** Towards the light (top left; y points down). */
const LIGHT = [-Math.SQRT1_2, -Math.SQRT1_2];
/** How much of a stitch slopes at each end, and at most how far (0.1 mm). */
const SLOPE = 0.32;
const SLOPE_MAX = 16;
/** Shorter ones are the end caps, which run along the column and do not cross it (0.1 mm). */
const SHORTEST = 20;

export interface Slope {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  /** Above 0: faces the light. Below 0: faces away. */
  light: number;
  step: number;
}

/** The sloping ends of the stitch that lands at command i: none where it goes straight on (a split stitch). */
export function puffSides({ xs, ys, cmds }: StitchPlan, i: number): Slope[] {
  const [ax, ay, bx, by] = [xs[i - 1], ys[i - 1], xs[i], ys[i]];
  const len = Math.hypot(bx - ax, by - ay);
  if (len < SHORTEST) return [];
  const [ux, uy] = [(bx - ax) / len, (by - ay) / len];
  const straightOn = (j: number) => j > 0 && j < cmds.length && cmds[j] === CMD.STITCH && ux * (xs[j] - xs[j - 1]) + uy * (ys[j] - ys[j - 1]) > 0;
  const out: Slope[] = [];
  const reach = Math.min(SLOPE_MAX, len * SLOPE);
  const slope = (x: number, y: number, dx: number, dy: number) => {
    const light = dx * LIGHT[0] + dy * LIGHT[1];
    const step = Math.min(PUFF_STEPS - 1, Math.floor(Math.abs(light) * PUFF_STEPS));
    // Steeper right at the edge, so the outer half is drawn once more.
    for (const r of [reach, reach / 2]) out.push({ x0: x, y0: y, x1: x - dx * r, y1: y - dy * r, light, step });
  };
  if (!straightOn(i - 1)) slope(ax, ay, -ux, -uy);
  if (!straightOn(i + 1)) slope(bx, by, ux, uy);
  return out;
}
