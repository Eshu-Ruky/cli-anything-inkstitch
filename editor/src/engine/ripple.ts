/** Ripple fill: rings that follow the outline in to a point, as one spiral line. */
import { offsetAreas } from './clip';
import { cumulative, dist, pointAt, pointInArea, type Area, type P } from './geom';

/** Points of the outline each ring is drawn through, about this far apart (0.1 mm). */
const STEP = 8;

/** The middle of a shape: its centre of mass, or where that is outside, its roomiest point. */
export function middleOf(area: Area): P {
  let a = 0;
  let x = 0;
  let y = 0;
  const [ox, oy] = area.outer[0];
  area.outer.forEach(([px, py], i) => {
    const [qx, qy] = area.outer[(i + 1) % area.outer.length];
    const k = (px - ox) * (qy - oy) - (qx - ox) * (py - oy);
    a += k;
    x += k * (px + qx - 2 * ox);
    y += k * (py + qy - 2 * oy);
  });
  const mass: P = a ? [ox + x / (3 * a), oy + y / (3 * a)] : [ox, oy];
  const whole = { outer: area.outer, holes: [] };
  if (pointInArea(mass, whole)) return mass;
  // Shrink the shape until almost nothing is left of it.
  let lo = 0;
  let hi = 5000;
  let last = [whole] as Area[];
  while (hi - lo > 1) {
    const mid = (lo + hi) / 2;
    const left = offsetAreas([whole], -mid);
    if (left.length) [lo, last] = [mid, left];
    else hi = mid;
  }
  const r = last[0].outer;
  return [r.reduce((s, p) => s + p[0], 0) / r.length, r.reduce((s, p) => s + p[1], 0) / r.length];
}

/** Where each part's rings close in: the chosen point in the part that holds it, or else its middle. */
export function rippleCenters(areas: Area[], center?: P | null): P[] {
  const own = center ? areas.findIndex((a) => pointInArea(center, { outer: a.outer, holes: [] })) : -1;
  return areas.map((a, i) => (center && (i === own || areas.length === 1) ? center : middleOf(a)));
}

/** One spiral per part, not yet clipped to the shape. Rings are at most `spacing` apart. */
export function rippleLines(areas: Area[], spacing: number, center?: P | null): P[][] {
  const centers = rippleCenters(areas, center);
  return areas.map((area, k) => {
    const c = centers[k];
    const ring = [...area.outer, area.outer[0]];
    const cum = cumulative(ring);
    const total = cum[cum.length - 1];
    const m = Math.max(12, Math.min(2000, Math.round(total / STEP)));
    const edge = Array.from({ length: m }, (_, i) => pointAt(ring, cum, (total * i) / m));
    const reach = Math.max(...edge.map((p) => dist(p, c)));
    const turns = Math.max(1, Math.min(400, Math.ceil(reach / Math.max(5, spacing))));
    const line: P[] = [];
    // The first ring is the outline itself; from there the line closes in evenly.
    for (let i = 0; i <= m * (turns + 1); i++) {
      const t = i < m ? 1 : 1 - (i - m) / (m * turns);
      const p = edge[i % m];
      const q: P = [c[0] + (p[0] - c[0]) * t, c[1] + (p[1] - c[1]) * t];
      if (!line.length || dist(line[line.length - 1], q) > 0.5) line.push(q);
    }
    return line;
  });
}
