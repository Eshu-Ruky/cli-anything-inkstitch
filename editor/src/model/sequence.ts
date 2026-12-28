import { geometryBounds, pathsOf, type P } from '../engine/geom';
import { colorBlocks } from './project';
import { CMD, type Bounds, type Project, type StitchObject, type StitchPlan } from './types';

const overlaps = (a: Bounds | null, b: Bounds | null) => !!a && !!b && a.minX <= b.maxX && b.minX <= a.maxX && a.minY <= b.maxY && b.minY <= a.maxY;

/** Outline points, thinned so long outlines stay cheap to search. */
function outline(o: StitchObject): P[] {
  const pts = pathsOf(o.geometry).flatMap((p) => p.points);
  const step = Math.max(1, Math.floor(pts.length / 400));
  return step === 1 ? pts : pts.filter((_, i) => i % step === 0);
}

/** Lettering starts in its first letter; other objects anywhere on their outline. */
function startPoints(o: StitchObject, pts: P[]): P[] {
  if (!o.text) return pts;
  const first = pathsOf(o.geometry)[0]?.points;
  return first?.length ? first : pts;
}

function nearest(pts: P[], q: P): { p: P; d: number } | null {
  let best: P | null = null;
  let bd = Infinity;
  for (const p of pts) {
    const d = Math.hypot(p[0] - q[0], p[1] - q[1]);
    if (d < bd) {
      bd = d;
      best = p;
    }
  }
  return best ? { p: best, d: bd } : null;
}

/**
 * Sewing order with shorter jumps: colours stay in the same order, and within each colour the
 * next object is the one closest to where the last one ended. Objects that overlap keep their
 * order (so a detail sewn on top of a fill of the same colour stays on top). Each object then
 * starts at its point nearest the previous end, which the engine already does by itself.
 */
export function shortestOrder(p: Project): StitchObject[] {
  const out: StitchObject[] = [];
  let cur: P | null = null;
  for (const block of colorBlocks(p)) {
    const items = block.objects.map((o) => ({ o, b: o.geometry.kind === 'stitches' ? null : geometryBounds(o.geometry), pts: outline(o) }));
    // must[i]: earlier objects in this colour that overlap object i and so must sew first.
    const must = items.map((it, i) => items.slice(0, i).filter((e) => overlaps(e.b, it.b)));
    const done = new Set<(typeof items)[number]>();
    while (done.size < items.length) {
      const ready = items.filter((it, i) => !done.has(it) && must[i].every((e) => done.has(e)));
      let pick = ready[0];
      if (cur) {
        let bd = Infinity;
        for (const it of ready) {
          const n = nearest(startPoints(it.o, it.pts), cur);
          if (n && n.d < bd) {
            bd = n.d;
            pick = it;
          }
        }
      }
      done.add(pick);
      out.push(pick.o);
      cur = endOf(pick.o, pick.pts, cur) ?? cur;
    }
  }
  // The ends are estimates, so keep the old order unless the new one is clearly shorter.
  return travelEstimate(out) < travelEstimate(p.objects) * 0.95 ? out : p.objects;
}

/**
 * Where an object roughly stops sewing: fills sweep from the start to the far side, so the
 * outline point farthest from where it starts (or its exit point, if it has one).
 */
function endOf(o: StitchObject, pts: P[], from: P | null): P | null {
  if (o.exit) return [o.exit[0], o.exit[1]];
  // Lettering sews letter by letter, so it ends in the last letter.
  if (o.text) {
    const paths = pathsOf(o.geometry);
    const last = paths[paths.length - 1]?.points;
    if (last?.length) return last[last.length - 1];
  }
  const start = o.entry ? ([o.entry[0], o.entry[1]] as P) : from ? (nearest(pts, from)?.p ?? null) : (pts[0] ?? null);
  if (!start) return null;
  let far = start;
  let fd = -1;
  for (const q of pts) {
    const d = Math.hypot(q[0] - start[0], q[1] - start[1]);
    if (d > fd) {
      fd = d;
      far = q;
    }
  }
  return far;
}

/** Rough length of the jumps between objects in this order (0.1 mm). */
export function travelEstimate(objects: StitchObject[]): number {
  let cur: P | null = null;
  let total = 0;
  for (const o of objects) {
    if (!o.visible) continue;
    const pts = outline(o);
    if (!pts.length) continue;
    if (cur) total += o.entry ? Math.hypot(o.entry[0] - cur[0], o.entry[1] - cur[1]) : (nearest(startPoints(o, pts), cur)?.d ?? 0);
    cur = endOf(o, pts, cur) ?? cur;
  }
  return total;
}

/** What the jumps between stitching cost in a computed plan: total length (0.1 mm) and trims. */
export function jumpCost(plan: StitchPlan): { length: number; trims: number } {
  let length = 0;
  let trims = 0;
  for (let i = 1; i < plan.cmds.length; i++) {
    if (plan.cmds[i] === CMD.JUMP) length += Math.hypot(plan.xs[i] - plan.xs[i - 1], plan.ys[i] - plan.ys[i - 1]);
    else if (plan.cmds[i] === CMD.TRIM) trims++;
  }
  return { length, trims };
}
