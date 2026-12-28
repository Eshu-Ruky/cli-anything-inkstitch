/**
 * Stitches that end up underneath: underlay and travel runs that later stitching sews over.
 * On fabric they are covered, so the realistic view leaves them out unless asked to show them.
 *
 * Works on any stitches (ours or a stitch file's). Walking the plan from the last stitch back,
 * a stitch counts as underneath when most of its length lies right under later stitches that
 * cross it at a clearly different angle (rows over underlay), or, for a travel run, when later
 * rows of its own thread lie close on both sides of it. Later rows beside a row of the top
 * layer only ever lie on one side (the rows sewn after it), so the top layer always stays.
 */
import { CMD, type StitchPlan } from '../model/types';

/** Grid cell (0.1 mm). */
const CELL = 1;
/** How near (cells) a later crossing stitch must pass: about half a row gap. */
const REACH = 2;
/** Angle bins over 180°. */
const BINS = 12;
/** Bins apart (×15°) that count as crossing. */
const CROSS = 2;
/** Shorter stitches (0.1 mm) go with their neighbours: row turns and row ends. */
const MIN_LEN = 12;
/** How far to each side (0.1 mm) later parallel rows may lie and still cover a travel run. */
const SIDE = 4;
/** Share of a stitch's length that must be covered. */
const COVERED = 0.7;

const crossMasks = Array.from({ length: BINS }, (_, b) => {
  let m = 0;
  for (let k = 0; k < BINS; k++) {
    const d = Math.abs(k - b);
    if (Math.min(d, BINS - d) >= CROSS) m |= 1 << k;
  }
  return m;
});

const cache = new WeakMap<StitchPlan, Uint8Array>();

/** Travel runs: 5+ running stitches in a row, each 0.8-3 mm, never turning back. Rows of a
 * fill or satin turn back at every row and use longer stitches, so they never qualify. */
export function travelRuns(xs: ArrayLike<number>, ys: ArrayLike<number>, cmds: ArrayLike<number>): Uint8Array {
  const n = cmds.length;
  const run = new Uint8Array(n);
  let start = -1;
  const flush = (end: number) => {
    if (start >= 0 && end - start >= 5) run.fill(1, start, end);
    start = -1;
  };
  for (let i = 1; i < n; i++) {
    const L = cmds[i] === CMD.STITCH ? Math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]) : 0;
    if (L < 8 || L > 30) {
      flush(i);
      continue;
    }
    if (start >= 0 && i >= 2) {
      const turn = (xs[i] - xs[i - 1]) * (xs[i - 1] - xs[i - 2]) + (ys[i] - ys[i - 1]) * (ys[i - 1] - ys[i - 2]);
      if (turn <= 0) flush(i);
    }
    if (start < 0) start = i;
  }
  flush(n);
  return run;
}

/** 1 for each command index whose stitch lies underneath later stitching. */
export function underneathStitches(plan: StitchPlan): Uint8Array {
  const hit = cache.get(plan);
  if (hit) return hit;
  const { xs, ys, cmds } = plan;
  const n = cmds.length;
  const out = new Uint8Array(n);
  const b = plan.bounds;
  if (!b || n < 2) {
    cache.set(plan, out);
    return out;
  }
  const pad = SIDE + REACH + 2;
  const x0 = b.minX - pad;
  const y0 = b.minY - pad;
  const w = Math.ceil((b.maxX - b.minX) / CELL) + 2 * pad + 1;
  const h = Math.ceil((b.maxY - b.minY) / CELL) + 2 * pad + 1;
  const idx = (x: number, y: number) => {
    const cx = Math.round((x - x0) / CELL);
    const cy = Math.round((y - y0) / CELL);
    return cx < 0 || cy < 0 || cx >= w || cy >= h ? -1 : cy * w + cx;
  };
  // Angles of later stitches: every thread (for crossing), and this thread only (for travel).
  const all = new Uint16Array(w * h);
  const own = new Uint16Array(w * h);
  const run = travelRuns(xs, ys, cmds);

  const crossedAt = (px: number, py: number, mask: number) => {
    for (let dy = -REACH; dy <= REACH; dy++) {
      for (let dx = -REACH; dx <= REACH; dx++) {
        if (dx * dx + dy * dy > REACH * REACH) continue;
        const c = idx(px + dx * CELL, py + dy * CELL);
        if (c >= 0 && all[c] & mask) return true;
      }
    }
    return false;
  };
  const bothSides = (px: number, py: number, nx: number, ny: number, near: number) => {
    let plus = false;
    let minus = false;
    for (let d = 2; d <= SIDE && !(plus && minus); d++) {
      if (!plus) {
        const c = idx(px + nx * d, py + ny * d);
        plus = c >= 0 && (own[c] & near) !== 0;
      }
      if (!minus) {
        const c = idx(px - nx * d, py - ny * d);
        minus = c >= 0 && (own[c] & near) !== 0;
      }
    }
    return plus && minus;
  };

  for (let i = n - 1; i >= 1; i--) {
    // Parallel cover only counts within one thread: another colour beside a row is its edge.
    if (cmds[i] === CMD.COLOR_CHANGE) own.fill(0);
    if (cmds[i] !== CMD.STITCH) continue;
    const ax = xs[i - 1];
    const ay = ys[i - 1];
    const dx = xs[i] - ax;
    const dy = ys[i] - ay;
    const len = Math.hypot(dx, dy);
    if (len < 1) continue;
    let a = Math.atan2(dy, dx);
    if (a < 0) a += Math.PI;
    const bin = Math.min(BINS - 1, Math.floor((a / Math.PI) * BINS));
    const steps = Math.max(2, Math.ceil(len / 2));
    if (len >= MIN_LEN) {
      const nx = -dy / len;
      const ny = dx / len;
      const near = (1 << bin) | (1 << ((bin + 1) % BINS)) | (1 << ((bin + BINS - 1) % BINS));
      let covered = 0;
      for (let k = 0; k <= steps; k++) {
        const px = ax + (dx * k) / steps;
        const py = ay + (dy * k) / steps;
        if (crossedAt(px, py, crossMasks[bin]) || (run[i] && bothSides(px, py, nx, ny, near))) covered++;
      }
      if (covered / (steps + 1) >= COVERED) out[i] = 1;
    }
    // Only stitches that show can cover what was sewn before them.
    if (out[i]) continue;
    const bit = 1 << bin;
    const paint = Math.ceil(len / CELL);
    for (let k = 0; k <= paint; k++) {
      const c = idx(ax + (dx * k) / paint, ay + (dy * k) / paint);
      if (c < 0) continue;
      all[c] |= bit;
      own[c] |= bit;
    }
  }
  // Short stitches (row ends, turns) go with the stitches around them: hidden when the
  // nearest longer stitches on both sides are hidden (underlay), shown otherwise (top layer).
  const long = (i: number) => cmds[i] === CMD.STITCH && Math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]) >= MIN_LEN;
  let prevHidden = 0;
  for (let i = 1; i < n; i++) {
    if (cmds[i] !== CMD.STITCH) {
      prevHidden = 0;
      continue;
    }
    if (long(i)) {
      prevHidden = out[i];
      continue;
    }
    if (!prevHidden) continue;
    let j = i + 1;
    while (j < n && cmds[j] === CMD.STITCH && !long(j)) j++;
    const nextHidden = j < n && cmds[j] === CMD.STITCH && out[j] === 1;
    if (nextHidden) for (let k = i; k < j; k++) out[k] = 1;
    i = j - 1;
  }
  cache.set(plan, out);
  return out;
}
