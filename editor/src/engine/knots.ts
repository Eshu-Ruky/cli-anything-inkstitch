/**
 * French knots: small raised rosettes, one by one, along a line or scattered in a shape.
 *
 * A machine cannot wrap thread round the needle, so a knot is imitated by piling thread up in
 * a ring: long stitches from edge to edge of a small circle, each passing a little beside the
 * centre, so the thread crosses itself in a ring round a dimple and stands up. A second,
 * smaller round turned by half a step sits on top. Same recipe as the command line tool's
 * knots (embroidery/knots.py), so both make the same knot.
 */
import { offsetAreas, areaOfAreas } from './clip';
import { dist, pointAt, cumulative, pointInArea, type Area, type P } from './geom';
import { rng } from './stipple';

/** Knot diameter: default and range (0.1 mm). */
export const KNOT_SIZE = 25;
export const KNOT_MIN = 15;
export const KNOT_MAX = 60;
/** Needle holes on the ring; prime, so every step closes. */
const POINTS = 11;
/** Points each stitch jumps over. */
const CHORD = 4;
/** The top round's size, of the bottom one. */
const UPPER = 0.72;
/** Bigger knots get more points (0.1 mm between holes). */
const MAX_HOLE_GAP = 9;
/** Most knots scattered in one object. */
export const MAX_KNOTS = 3000;

const isPrime = (n: number) => {
  for (let k = 2; k * k <= n; k++) if (n % k === 0) return false;
  return true;
};

/** Needle points of one knot. It starts and ends in the dimple, where the ties are hidden. */
export function knotPoints([cx, cy]: P, size: number): P[] {
  let n = Math.max(POINTS, Math.ceil((Math.PI * size) / MAX_HOLE_GAP));
  while (!isPrime(n)) n++;
  const step = Math.max(2, Math.round((n * CHORD) / POINTS));
  const out: P[] = [[cx, cy]];
  for (let layer = 0; layer < 2; layer++) {
    const r = (size / 2) * UPPER ** layer;
    const turn = (layer * Math.PI) / n;
    for (let i = 0; i <= n; i++) {
      const a = turn + (2 * Math.PI * ((i * step) % n)) / n;
      out.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
    }
  }
  out.push([cx, cy]);
  return out;
}

/** Points `spacing` apart (stretched so whole gaps fit) along a line, both ends included. */
export function along(line: P[], spacing: number, closed: boolean): P[] {
  const path = closed ? [...line, line[0]] : line;
  const cum = cumulative(path);
  const total = cum[cum.length - 1];
  if (!(total > 0)) return line.slice(0, 1);
  const gaps = Math.max(closed ? 3 : 1, Math.round(total / Math.max(1, spacing)));
  return Array.from({ length: closed ? gaps : gaps + 1 }, (_, i) => pointAt(path, cum, (total * i) / gaps));
}

/** Where the knots of a line go. A line shorter than a knot is one knot, in its middle. */
export function lineKnots(line: P[], closed: boolean, size: number, spacing: number): P[] {
  const cum = cumulative(closed ? [...line, line[0]] : line);
  const total = cum[cum.length - 1];
  if (total < size) return [pointAt(line, cumulative(line), total / 2)];
  return along(line, Math.max(size, spacing), closed);
}

/**
 * Random knot centres at least `spacing` apart whose knots stay inside the shape, in a short
 * sewing order. The same seed gives the same scatter.
 */
export function scatterKnots(areas: Area[], size: number, spacing: number, seed: number): P[] {
  const gap = Math.max(size, spacing);
  const rand = rng(seed);
  const out: P[] = [];
  const grid = new Map<string, P[]>();
  const clear = (p: P) => {
    const [gx, gy] = [Math.floor(p[0] / gap), Math.floor(p[1] / gap)];
    for (let i = gx - 1; i <= gx + 1; i++) for (let j = gy - 1; j <= gy + 1; j++) for (const q of grid.get(`${i},${j}`) ?? []) if (dist(p, q) < gap) return false;
    return true;
  };
  for (const room of offsetAreas(areas, -size / 2)) {
    const xs = room.outer.map((p) => p[0]);
    const ys = room.outer.map((p) => p[1]);
    const [x0, y0, x1, y1] = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    // Darts until the shape is full: about 40 misses per place there is.
    const tries = Math.min(200_000, Math.floor((60 * areaOfAreas([room])) / gap ** 2) + 200);
    for (let k = 0; k < tries && out.length < MAX_KNOTS; k++) {
      const p: P = [x0 + rand() * (x1 - x0), y0 + rand() * (y1 - y0)];
      if (!clear(p) || !pointInArea(p, room)) continue;
      out.push(p);
      const c = `${Math.floor(p[0] / gap)},${Math.floor(p[1] / gap)}`;
      grid.set(c, [...(grid.get(c) ?? []), p]);
    }
  }
  return shortWay(out);
}

/** Nearest-next from the leftmost, then 2-opt: a short way round. */
export function shortWay(centres: P[]): P[] {
  const left = [...centres].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (left.length < 3) return left;
  const path = [left.shift()!];
  while (left.length) {
    const cur = path[path.length - 1];
    let bi = 0;
    for (let i = 1; i < left.length; i++) if (dist(cur, left[i]) < dist(cur, left[bi])) bi = i;
    path.push(left.splice(bi, 1)[0]);
  }
  for (let round = 0, better = path.length <= 400; better && round < 8; round++) {
    better = false;
    for (let i = 0; i < path.length - 2; i++)
      for (let j = i + 2; j < path.length - 1; j++) {
        const old = dist(path[i], path[i + 1]) + dist(path[j], path[j + 1]);
        const now = dist(path[i], path[j]) + dist(path[i + 1], path[j + 1]);
        if (now < old - 1e-9) {
          path.splice(i + 1, j - i, ...path.slice(i + 1, j + 1).reverse());
          better = true;
        }
      }
  }
  return path;
}
