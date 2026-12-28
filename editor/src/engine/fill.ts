import type { FillTexture } from '../model/types';
import { runStitches } from './run';
import { rdp, staysUnder } from './travel';
import { dist, lerp, pointInArea, rotate, type Area, type P } from './geom';

export interface FillOptions {
  /** Row direction in degrees, counter-clockwise as seen on screen. */
  angleDeg: number;
  /** Row spacing, 0.1 mm. */
  spacing: number;
  /** Max stitch length along a row, 0.1 mm. */
  stitchLen: number;
  /** Pull compensation added across each row (total, 0.1 mm). */
  pullComp?: number;
  /** 'tatami' = rows split into staggered stitches; 'satin' = zigzag across rows. */
  mode?: 'tatami' | 'satin';
  /** Satin mode: split stitches wider than this. */
  splitAbove?: number;
  /** These rows are the finished surface: moving between their sections must not cross rows already sewn. */
  top?: boolean;
  /** Open rows (trapunto): never stitch across the shape, start a new group instead. */
  edgeOnly?: boolean;
  startNear?: P | null;
  /** Random (but repeatable) stitch offsets per row instead of the regular brick pattern. */
  randomShift?: boolean;
  /** Lines carved into the fill: every row gets a needle point where it crosses them. */
  carve?: P[][];
  /** Needle points line up into a pattern instead of the brick (ideas from heatstitch's textures). */
  texture?: FillTexture;
  /** Texture size, 0.1 mm. */
  textureSize?: number;
  /** Fade: row spacing grows from `spacing` to this across the rows (0.1 mm; 0 or less = off). */
  fadeTo?: number;
  /** Fade the other way: dense at the far side. */
  fadeReverse?: boolean;
  /** Curved fill: rows follow this line (parallel copies of it); angleDeg then turns rows relative to it. */
  guide?: P[] | null;
}

/**
 * Coordinates along a guide line: s = distance along it, t = distance to its left (on screen,
 * y down). Rows of constant t are parallel copies of the line, evenly spaced across it, so
 * stitches turn with the line like a ribbon. The line is smoothed, and carries straight on past
 * its ends so the whole shape is covered.
 */
export function guideFrame(guide: P[]): { toST(p: P): P; fromST(p: P): P } {
  // Resample about every 2 mm, then smooth so the rows don't kink at the clicked points.
  const raw: P[] = [];
  for (let i = 0; i < guide.length; i++) {
    if (i === 0) {
      raw.push(guide[0]);
      continue;
    }
    const a = guide[i - 1];
    const b = guide[i];
    const n = Math.max(1, Math.ceil(dist(a, b) / 20));
    for (let k = 1; k <= n; k++) raw.push(lerp(a, b, k / n));
  }
  let pts = raw;
  for (let pass = 0; pass < 3; pass++) {
    pts = pts.map((p, i) => (i === 0 || i === pts.length - 1 ? p : ([(pts[i - 1][0] + 2 * p[0] + pts[i + 1][0]) / 4, (pts[i - 1][1] + 2 * p[1] + pts[i + 1][1]) / 4] as P)));
  }
  const unit = (a: P, b: P): P => {
    const d = dist(a, b) || 1;
    return [(b[0] - a[0]) / d, (b[1] - a[1]) / d];
  };
  const EXT = 6000;
  const t0 = unit(pts[0], pts[Math.min(1, pts.length - 1)]);
  const t1 = unit(pts[Math.max(0, pts.length - 2)], pts[pts.length - 1]);
  const line: P[] = [[pts[0][0] - t0[0] * EXT, pts[0][1] - t0[1] * EXT], ...pts, [pts[pts.length - 1][0] + t1[0] * EXT, pts[pts.length - 1][1] + t1[1] * EXT]];
  // Cumulative length, and normals at each point (averaged across the two segments).
  const S: number[] = [0];
  const segN: P[] = [];
  for (let i = 1; i < line.length; i++) {
    S.push(S[i - 1] + dist(line[i - 1], line[i]));
    const u = unit(line[i - 1], line[i]);
    segN.push([u[1], -u[0]]); // left of travel on screen (y down)
  }
  const N: P[] = line.map((_, i) => {
    const a = segN[Math.max(0, i - 1)];
    const b = segN[Math.min(segN.length - 1, i)];
    const m: P = [a[0] + b[0], a[1] + b[1]];
    const d = Math.hypot(m[0], m[1]) || 1;
    return [m[0] / d, m[1] / d];
  });
  const normalAt = (i: number, u: number): P => {
    const m: P = [N[i][0] + (N[i + 1][0] - N[i][0]) * u, N[i][1] + (N[i + 1][1] - N[i][1]) * u];
    const d = Math.hypot(m[0], m[1]) || 1;
    return [m[0] / d, m[1] / d];
  };
  return {
    toST(p: P): P {
      let best = 0;
      let bu = 0;
      let bd = Infinity;
      for (let i = 0; i + 1 < line.length; i++) {
        const a = line[i];
        const b = line[i + 1];
        const vx = b[0] - a[0];
        const vy = b[1] - a[1];
        const len2 = vx * vx + vy * vy || 1;
        const u = Math.max(0, Math.min(1, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / len2));
        const d = Math.hypot(a[0] + vx * u - p[0], a[1] + vy * u - p[1]);
        if (d < bd) {
          bd = d;
          best = i;
          bu = u;
        }
      }
      const a = line[best];
      const b = line[best + 1];
      const q: P = [a[0] + (b[0] - a[0]) * bu, a[1] + (b[1] - a[1]) * bu];
      const n = normalAt(best, bu);
      return [S[best] + (S[best + 1] - S[best]) * bu, (p[0] - q[0]) * n[0] + (p[1] - q[1]) * n[1]];
    },
    fromST([s, t]: P): P {
      let lo = 0;
      let hi = S.length - 1;
      if (s <= 0) hi = 1;
      else if (s >= S[hi]) lo = hi - 1;
      else {
        while (hi - lo > 1) {
          const m = (lo + hi) >> 1;
          if (S[m] <= s) lo = m;
          else hi = m;
        }
      }
      const u = (s - S[lo]) / (S[hi] - S[lo] || 1);
      const a = line[lo];
      const b = line[hi];
      const n = normalAt(lo, Math.max(0, Math.min(1, u)));
      return [a[0] + (b[0] - a[0]) * u + n[0] * t, a[1] + (b[1] - a[1]) * u + n[1] * t];
    },
  };
}

/** Row direction of a guide line: from its first point to its last. */
export function guideAngle(guide: P[]): number {
  const a = guide[0];
  const b = guide[guide.length - 1];
  // Screen y points down; angles turn counter-clockwise on screen.
  return (Math.atan2(-(b[1] - a[1]), b[0] - a[0]) * 180) / Math.PI;
}

/** Add points along each edge so a warped outline keeps its shape (0.1 mm). An `open` line has no edge from its end back to its start. */
function densify(ring: P[], step: number, open = false): P[] {
  const out: P[] = [];
  for (let i = 0; i < ring.length; i++) {
    if (open && i === ring.length - 1) return [...out, ring[i]];
    const p = ring[i];
    const q = ring[(i + 1) % ring.length];
    out.push(p);
    const n = Math.floor(dist(p, q) / step);
    for (let k = 1; k < n; k++) out.push(lerp(p, q, k / n));
  }
  return out;
}

/** Longest way taken under rows still to come (0.1 mm). */
const UNDER_MAX = 1500;

interface Seg {
  row: number;
  y: number;
  x0: number;
  x1: number;
  used: boolean;
}

/** Scanline row segments of the (rotated) areas. With fadeTo, rows spread out from `spacing` to `fadeTo` across the area. */
export function rowSegments(areas: Area[], spacing: number, pullComp = 0, minRow = 1, fadeTo = 0, fadeReverse = false): Seg[][] {
  let ymin = Infinity;
  let ymax = -Infinity;
  const edges: [P, P][] = [];
  for (const a of areas) {
    for (const ring of [a.outer, ...a.holes]) {
      for (let i = 0; i < ring.length; i++) {
        const p = ring[i];
        const q = ring[(i + 1) % ring.length];
        edges.push([p, q]);
        ymin = Math.min(ymin, p[1]);
        ymax = Math.max(ymax, p[1]);
      }
    }
  }
  const rows: Seg[][] = [];
  if (!isFinite(ymin) || spacing <= 0) return rows;
  const ys: number[] = [];
  if (fadeTo > spacing) {
    // Spacing grows linearly with the distance across the area.
    const span = ymax - ymin;
    if (fadeReverse) {
      // Dense at the far side, spreading out towards the near side.
      for (let y = ymax - spacing / 2; y > ymin; y -= spacing + ((fadeTo - spacing) * (ymax - y)) / span) ys.push(y);
      ys.reverse();
    } else {
      for (let y = ymin + spacing / 2; y < ymax; y += spacing + ((fadeTo - spacing) * (y - ymin)) / span) ys.push(y);
    }
  } else {
    const k0 = Math.ceil(ymin / spacing - 0.5);
    const k1 = Math.floor(ymax / spacing - 0.5);
    for (let k = k0; k <= k1; k++) ys.push((k + 0.5) * spacing);
  }
  for (let k = 0; k < ys.length; k++) {
    const y = ys[k];
    const xs: number[] = [];
    for (const [p, q] of edges) {
      if ((p[1] <= y && q[1] > y) || (q[1] <= y && p[1] > y)) {
        xs.push(p[0] + ((y - p[1]) / (q[1] - p[1])) * (q[0] - p[0]));
      }
    }
    xs.sort((a, b) => a - b);
    const row: Seg[] = [];
    for (let i = 0; i + 1 < xs.length; i += 2) {
      const x0 = xs[i] - pullComp / 2;
      const x1 = xs[i + 1] + pullComp / 2;
      if (x1 - x0 >= minRow) row.push({ row: k, y, x0, x1, used: false });
    }
    rows.push(row);
  }
  return rows;
}

/**
 * Fill closed areas with rows. Returns groups of points; each group is sewn continuously,
 * and the caller inserts jumps (and trims) between groups.
 */
export function fillAreas(areas: Area[], opts: FillOptions): P[][] {
  if (areas.length === 0) return [];
  const guide = opts.guide && opts.guide.length >= 2 && dist(opts.guide[0], opts.guide[opts.guide.length - 1]) > 10 ? opts.guide : null;
  const theta = (opts.angleDeg * Math.PI) / 180;
  const mode = opts.mode ?? 'tatami';
  const L = Math.max(5, opts.stitchLen);
  // Travel under rows still to come hides it only when the rows close up over it.
  const top = opts.top && !opts.edgeOnly;
  // Rotate so that rows are horizontal. With a guide line, work in distance-along and
  // distance-across the line instead: straight rows there are parallel copies of the line here.
  const frame = guide ? guideFrame(guide) : null;
  // (angleDeg still turns the rows within that frame: 90 crosses the line, for underlay.)
  const toFill = (p: P): P => rotate(frame ? frame.toST(p) : p, theta);
  const fromFill = (p: P): P => {
    const q = rotate(p, -theta);
    return frame ? frame.fromST(q) : q;
  };
  const ring = (r: P[]) => (frame ? densify(r, 10) : r).map(toFill);
  const rot: Area[] = areas.map((a) => ({
    outer: ring(a.outer),
    holes: a.holes.map(ring),
  }));
  // Carved lines in row space: each row is forced to put a needle point where it crosses them.
  const carve = (opts.carve ?? []).filter((l) => l.length >= 2).map((l) => densify(l, 10, true).map(toFill));
  const carveXs = (y: number, lo: number, hi: number): number[] => {
    const xs: number[] = [];
    for (const l of carve)
      for (let i = 1; i < l.length; i++) {
        const [a, b] = [l[i - 1], l[i]];
        if ((a[1] - y) * (b[1] - y) > 0 || a[1] === b[1]) continue;
        const x = a[0] + ((y - a[1]) / (b[1] - a[1])) * (b[0] - a[0]);
        if (x > lo && x < hi) xs.push(x);
      }
    return xs;
  };
  // Rows shorter than ~1 mm (sharp tips, glyph serifs) would only add tiny stitches.
  const rows = rowSegments(rot, opts.spacing, opts.pullComp ?? 0, 10, mode === 'tatami' ? opts.fadeTo ?? 0 : 0, !!opts.fadeReverse);
  const all: Seg[] = rows.flat();
  if (all.length === 0) return [];

  // Row heights in order (an empty row takes its neighbour's, so the list stays sorted).
  const rowY: number[] = [];
  for (const row of rows) rowY.push(row[0]?.y ?? rowY[rowY.length - 1] ?? all[0].y);

  let cur: P = opts.startNear ? toFill(opts.startNear) : [all[0].x0, all[0].y];
  const groups: P[][] = [];
  let group: P[] = [];
  let remaining = all.length;

  const nearestUnused = (): Seg => {
    let best = all[0];
    let bd = Infinity;
    for (const s of all) {
      if (s.used) continue;
      const d = Math.min(dist(cur, [s.x0, s.y]), dist(cur, [s.x1, s.y]));
      if (d < bd) {
        bd = d;
        best = s;
      }
    }
    return best;
  };

  // A point some row still to come passes over.
  const unsewn = ([x, y]: P): boolean => {
    let lo = 0;
    let hi = rows.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (rowY[mid] < y) lo = mid + 1;
      else hi = mid;
    }
    const near = lo > 0 && y - rowY[lo - 1] < rowY[lo] - y ? lo - 1 : lo;
    return rows[near].some((s) => !s.used && x >= s.x0 && x <= s.x1);
  };

  const overlapping = (s: Seg, rowIdx: number): Seg | null => {
    const row = rows[rowIdx];
    if (!row) return null;
    let best: Seg | null = null;
    let bd = Infinity;
    for (const c of row) {
      if (c.used || c.x1 < s.x0 || c.x0 > s.x1) continue;
      const d = Math.min(Math.abs(c.x0 - cur[0]), Math.abs(c.x1 - cur[0]));
      if (d < bd) {
        bd = d;
        best = c;
      }
    }
    return best;
  };

  // The unsewn sections of a neighbouring row that touch s.
  const touching = (s: Seg, step: number): Seg[] => (rows[s.row + step] ?? []).filter((c) => !c.used && c.x1 >= s.x0 && c.x0 <= s.x1);

  // From s, on through unsewn sections in one direction, to where they end.
  const farEnd = (s: Seg, step: number): Seg => {
    for (let next = touching(s, step)[0]; next; next = touching(s, step)[0]) s = next;
    return s;
  };

  /**
   * The way from the needle to a section, under rows still to come: a list of points, or null.
   * `froms` are the unsewn sections beside the needle.
   */
  const wayUnder = (froms: Seg[], target: Seg): P[] | null => {
    const back = new Map<Seg, Seg | null>(froms.map((s) => [s, null]));
    const queue = [...froms];
    for (let i = 0; i < queue.length && !back.has(target); i++)
      for (const step of [1, -1])
        for (const c of touching(queue[i], step))
          if (!back.has(c)) {
            back.set(c, queue[i]);
            queue.push(c);
          }
    if (!back.has(target)) return null;
    const path: Seg[] = [];
    for (let s: Seg | null = target; s; s = back.get(s) ?? null) path.unshift(s);
    const pts: P[] = [cur];
    let x = cur[0];
    for (const s of path) {
      const m = Math.min(5, (s.x1 - s.x0) / 2);
      x = Math.max(s.x0 + m, Math.min(s.x1 - m, x));
      pts.push([x, s.y]);
    }
    const end: P = Math.abs(x - target.x0) <= Math.abs(x - target.x1) ? [target.x0, target.y] : [target.x1, target.y];
    if (length(pts) > UNDER_MAX) return null;
    // Corners can leave points very close together, and very short stitches break thread.
    const way: P[] = [];
    let last = cur;
    for (const p of runStitches(rdp([...pts, end], 2), false, Math.min(L, 30)).slice(1, -1))
      if (dist(last, p) >= 12 && dist(p, end) >= 12) {
        way.push(p);
        last = p;
      }
    return [...way, end];
  };

  // The unsewn sections that hang together with s.
  const branch = (s: Seg): Set<Seg> => {
    const seen = new Set([s]);
    for (const q of seen) for (const step of [1, -1]) for (const c of touching(q, step)) seen.add(c);
    return seen;
  };

  /**
   * Where the rows fork or join, the order decides whether the thread must later cross finished
   * rows. So a side branch is sewn first, from its far end back to the fork: the needle goes there
   * under rows still to come. Returns the section to go to, or null to carry on.
   */
  const sideBranch = (s: Seg, step: number): Seg | null => {
    const ahead = touching(s, step);
    if (ahead.length === 0) return null;
    // A join: another branch runs into the next row from this side.
    for (const a of ahead) {
      const beside = touching(a, -step);
      if (beside.length) return farEnd(beside[0], -step);
    }
    // A fork into branches that do not meet again: the smaller ones first.
    if (ahead.length > 1) {
      const parts = ahead.map(branch);
      const small = parts.reduce((a, b) => (b.size < a.size ? b : a));
      if (ahead.some((a) => !small.has(a))) return farEnd(ahead[parts.indexOf(small)], step);
    }
    return null;
  };

  let goTo: { seg: Seg; dir: number } | null = null;
  if (top) {
    const first = nearestUnused();
    if (touching(first, 1).length && touching(first, -1).length) {
      // Starting halfway would leave the other half behind finished rows: go to the end first.
      const seg = farEnd(first, -1);
      const from: P = dist(cur, [first.x0, first.y]) <= dist(cur, [first.x1, first.y]) ? [first.x0, first.y] : [first.x1, first.y];
      cur = from;
      const way = wayUnder([first], seg);
      if (way) {
        group.push(from, ...way);
        cur = way[way.length - 1];
        goTo = { seg, dir: 1 };
      }
    }
  }

  while (remaining > 0) {
    let seg = goTo?.seg ?? nearestUnused();
    // Travel to the new chain: stitch along the way if the path stays inside, else jump.
    const start: P = dist(cur, [seg.x0, seg.y]) <= dist(cur, [seg.x1, seg.y]) ? [seg.x0, seg.y] : [seg.x1, seg.y];
    if (group.length > 0 && !goTo) {
      if (opts.edgeOnly ? dist(cur, start) <= 5 : travelInside(cur, start, rot) && (!top || dist(cur, start) <= 15 || staysUnder(cur, [start], unsewn))) {
        group.push(...travelPoints(cur, start, Math.min(L, 30)));
      } else {
        groups.push(group);
        group = [];
      }
    }
    const dir: number = goTo?.dir ?? (overlapping(seg, seg.row + 1) ? 1 : -1);
    goTo = null;
    const chain: { seg: Seg; from: number; to: number }[] = [];
    let atX = start[0];
    let chainEnd: P[] = [];
    for (;;) {
      seg.used = true;
      remaining--;
      const fromLeft = Math.abs(atX - seg.x0) <= Math.abs(atX - seg.x1);
      const from = fromLeft ? seg.x0 : seg.x1;
      const to = fromLeft ? seg.x1 : seg.x0;
      chain.push({ seg, from, to });
      cur = [to, seg.y];
      atX = to;
      if (top) {
        const side = sideBranch(seg, dir);
        let way = side && wayUnder(touching(seg, dir), side);
        if (side && way) {
          // The row may have ended on the far side, and going back along it would show beside the
          // next row. Then leave this row for later, and go from the near side.
          if (chain.length > 1) {
            seg.used = false;
            const end = cur;
            cur = [chain[chain.length - 2].to, chain[chain.length - 2].seg.y];
            const nearer = wayUnder([seg], side);
            if (nearer && length([cur, ...nearer]) < 0.8 * length([end, ...way])) {
              way = nearer;
              chain.pop();
              remaining++;
            } else {
              seg.used = true;
              cur = end;
            }
          }
          chainEnd = way;
          goTo = { seg: side, dir: touching(side, dir).length ? dir : -dir };
          break;
        }
      }
      const next = overlapping(seg, seg.row + dir);
      if (!next) break;
      // The next row starts well along: straight there would cross the fabric, so go round the edge.
      if (opts.edgeOnly && Math.min(Math.abs(atX - next.x0), Math.abs(atX - next.x1)) > Math.max(15, opts.spacing * 2)) break;
      seg = next;
    }
    if (mode === 'satin') {
      const pts: P[] = chain.map((c) => [c.from, c.seg.y] as P);
      const last = chain[chain.length - 1];
      pts.push([last.to, last.seg.y]);
      const split = opts.splitAbove ?? Infinity;
      for (let i = 0; i < pts.length; i++) {
        if (i > 0) group.push(...splitStitch(pts[i - 1], pts[i], split, i));
        else if (group.length === 0 || dist(group[group.length - 1], pts[0]) > 0.5) group.push(pts[0]);
      }
    } else {
      const tex = opts.texture && opts.texture !== 'none' ? { kind: opts.texture, size: Math.max(20, opts.textureSize ?? 120) } : undefined;
      for (const c of chain) {
        const forced = carve.length ? carveXs(c.seg.y, Math.min(c.from, c.to), Math.max(c.from, c.to)) : [];
        group.push(...rowStitches(c.from, c.to, c.seg.y, c.seg.row, L, opts.randomShift, tex, forced));
      }
    }
    if (chainEnd.length) {
      group.push(...chainEnd);
      cur = chainEnd[chainEnd.length - 1];
    }
  }
  if (group.length) groups.push(group);
  return groups.map((grp) => grp.map(fromFill));
}

/**
 * How far a texture shifts the needle points of the row at y (0.1 mm, before wrapping to one stitch length).
 * Neighbouring rows shift a little each, so their needle points line up into the texture's lines.
 * Herringbone flips direction every column, so it also depends on which column x falls in.
 */
export function textureShift(kind: Exclude<FillTexture, 'none'>, size: number, y: number, x: number, L: number): number {
  const u = y / size;
  switch (kind) {
    case 'zigzag':
      return size * Math.abs(u - Math.floor(u + 0.5)); // triangle wave, 45° lines that turn every half size
    case 'swell':
      return (size / 4) * (1 + Math.sin(2 * Math.PI * u));
    case 'steps':
      return Math.floor(u * 4) * (L / 3);
    case 'herringbone':
      return Math.floor(x / size) % 2 === 0 ? y : -y;
    case 'diamond': {
      // Embossed diamonds: zigzag lines that flip every column, so they meet in diamonds.
      const tri = size * Math.abs(u - Math.floor(u + 0.5));
      return Math.floor(x / size) % 2 === 0 ? tri : -tri;
    }
    case 'basket':
      // Basket weave: blocks whose needle lines turn every half size, alternating like a chequerboard.
      return (Math.floor(u * 2) + Math.floor(x / size)) % 2 === 0 ? 0 : L / 2;
    case 'scales': {
      // Fish scales: arcs that repeat across and down, offset every other band.
      const band = Math.floor(u);
      const cx = ((x / size + (band % 2 ? 0.5 : 0)) % 1) - 0.5;
      return size * 0.5 * Math.sqrt(Math.max(0, 0.25 - cx * cx)) + (u - band) * size * 0.3;
    }
  }
}

/** Stitch points across one tatami row with a brick offset between rows (or a texture's shift). */
export function rowStitches(
  from: number,
  to: number,
  y: number,
  row: number,
  L: number,
  random = false,
  texture?: { kind: Exclude<FillTexture, 'none'>; size: number },
  forced: number[] = [],
): P[] {
  const out: P[] = [[from, y]];
  const lo = Math.min(from, to);
  const hi = Math.max(from, to);
  const minGap = L * 0.3;
  const xs: number[] = [];
  const wrap = (v: number) => ((v % L) + L) % L;
  if (texture) {
    // Herringbone needs a fresh offset in each column; the others use one offset for the whole row.
    const col = texture.kind === 'herringbone' || texture.kind === 'diamond' || texture.kind === 'basket' ? texture.size : texture.kind === 'scales' ? texture.size / 6 : Infinity;
    let a = lo;
    while (a < hi) {
      const b = Math.min(hi, Number.isFinite(col) ? (Math.floor(a / col) + 1) * col : hi);
      const off = wrap(textureShift(texture.kind, texture.size, y, a, L));
      let k = Math.ceil((a - off) / L);
      for (let x = k * L + off; x < b; k++, x = k * L + off) if (x >= lo + minGap && x < hi - minGap) xs.push(x);
      a = b;
    }
    // Column edges can leave two needle points very close, or far apart: drop the first, split the second.
    const tidy: number[] = [];
    let prev = lo;
    for (const x of xs) {
      if (x - prev < minGap) continue;
      if (x - prev > L * 1.5) for (let n = Math.ceil((x - prev) / L), j = 1; j < n; j++) tidy.push(prev + ((x - prev) * j) / n);
      tidy.push(x);
      prev = x;
    }
    if (hi - prev > L * 1.5) for (let n = Math.ceil((hi - prev) / L), j = 1; j < n; j++) tidy.push(prev + ((hi - prev) * j) / n);
    xs.splice(0, xs.length, ...tidy.filter((x) => x < hi - minGap));
  } else {
    const off = random ? rowNoise(row) * L : (((row % 2) + 2) % 2) * (L / 2);
    let k = Math.ceil((lo + minGap - off) / L);
    for (let x = k * L + off; x < hi - minGap; k++, x = k * L + off) xs.push(x);
  }
  if (forced.length) {
    // Carving: needle points on the carved lines; regular ones too close to them move out of the way.
    const keep = xs.filter((x) => forced.every((f) => Math.abs(x - f) >= minGap));
    const fs = forced.filter((f) => f > lo + minGap * 0.5 && f < hi - minGap * 0.5);
    xs.splice(0, xs.length, ...[...keep, ...fs].sort((a, b) => a - b));
  }
  if (from > to) xs.reverse();
  for (const x of xs) out.push([x, y]);
  out.push([to, y]);
  return out;
}

/** Repeatable pseudo-random 0–1 per row. */
function rowNoise(row: number): number {
  const x = Math.sin(row * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
}

/** Split a long stitch into equal parts; odd stitches get a staggered split point. */
export function splitStitch(a: P, b: P, maxLen: number, index: number): P[] {
  const d = dist(a, b);
  if (!(d > maxLen)) return [b];
  const n = Math.ceil(d / maxLen);
  const out: P[] = [];
  if (index % 2 === 1) for (let j = 1; j <= n; j++) out.push(lerp(a, b, (j - 0.5) / n));
  else for (let j = 1; j < n; j++) out.push(lerp(a, b, j / n));
  out.push(b);
  return out;
}

function length(pts: P[]): number {
  let len = 0;
  for (let i = 1; i < pts.length; i++) len += dist(pts[i - 1], pts[i]);
  return len;
}

function travelInside(a: P, b: P, areas: Area[]): boolean {
  const d = dist(a, b);
  if (d < 15) return true;
  const n = Math.ceil(d / 5);
  for (let i = 1; i < n; i++) {
    const p = lerp(a, b, i / n);
    if (!areas.some((ar) => pointInArea(p, ar))) return false;
  }
  return true;
}

function travelPoints(a: P, b: P, maxLen: number): P[] {
  const d = dist(a, b);
  const n = Math.max(1, Math.ceil(d / maxLen));
  const out: P[] = [];
  for (let i = 1; i <= n; i++) out.push(lerp(a, b, i / n));
  return out;
}
