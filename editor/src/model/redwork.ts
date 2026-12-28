import { pathsOf, type P } from '../engine/geom';
import { newId } from './project';
import type { Pt, StitchObject } from './types';

/**
 * Redwork: sew a line drawing as one continuous run, with no jumps or trims. The lines are
 * split where they cross or touch, and each piece is sewn out and back (twice, the classic
 * redwork look), so the needle always returns along a line it has sewn. Lines that don't
 * touch any others make separate runs, one per connected group.
 */
export function redworkRoutes(paths: P[][], tol = 5): P[][] {
  type Seg = { path: number; i: number; a: P; b: P };
  const segs: Seg[] = [];
  paths.forEach((pts, path) => {
    for (let i = 0; i + 1 < pts.length; i++) segs.push({ path, i, a: pts[i], b: pts[i + 1] });
  });
  // Where each path must be split: crossings and touching ends, as (segment index + t).
  const cuts: number[][] = paths.map((pts) => [0, Math.max(0, pts.length - 1)]);
  const MAX = 6000;
  if (segs.length <= MAX) {
    for (let s = 0; s < segs.length; s++) {
      const A = segs[s];
      for (let k = s + 1; k < segs.length; k++) {
        const B = segs[k];
        if (A.path === B.path && Math.abs(A.i - B.i) <= 1) continue;
        const hit = crossing(A.a, A.b, B.a, B.b);
        if (hit) {
          cuts[A.path].push(A.i + hit[0]);
          cuts[B.path].push(B.i + hit[1]);
        }
      }
    }
    // An end that stops on another line (a T) joins it there.
    paths.forEach((pts, path) => {
      for (const end of [pts[0], pts[pts.length - 1]]) {
        for (const S of segs) {
          if (S.path === path) continue;
          const t = projectT(end, S.a, S.b);
          if (t > 0 && t < 1 && dist(end, lerp(S.a, S.b, t)) <= tol) cuts[S.path].push(S.i + t);
        }
      }
    });
  }
  // Split the paths into pieces between cuts.
  const pieces: P[][] = [];
  paths.forEach((pts, path) => {
    const cs = [...new Set(cuts[path].map((c) => Math.round(c * 1e6) / 1e6))].sort((x, y) => x - y);
    for (let j = 0; j + 1 < cs.length; j++) {
      const piece = slice(pts, cs[j], cs[j + 1]);
      if (piece.length >= 2 && length(piece) > 0.5) pieces.push(piece);
    }
  });
  // Nodes: piece ends that meet (within tol) are one node.
  const nodes: P[] = [];
  const nodeOf = (p: P): number => {
    for (let n = 0; n < nodes.length; n++) if (dist(nodes[n], p) <= tol) return n;
    nodes.push(p);
    return nodes.length - 1;
  };
  const edges = pieces.map((pts) => ({ pts, u: nodeOf(pts[0]), v: nodeOf(pts[pts.length - 1]) }));
  const adj: number[][] = nodes.map(() => []);
  edges.forEach((e, i) => {
    adj[e.u].push(i);
    if (e.v !== e.u) adj[e.v].push(i);
  });
  const used = new Array(edges.length).fill(false);
  const seen = new Array(nodes.length).fill(false);
  const walk = (e: number, from: number): P[] => (edges[e].u === from ? edges[e].pts : [...edges[e].pts].reverse());
  const routes: P[][] = [];
  // Start each group at the first drawn line's start, in drawing order.
  for (const e0 of edges.keys()) {
    const start = edges[e0].u;
    if (seen[start] || used[e0]) continue;
    const route: P[] = [nodes[start]];
    const stack: { node: number; i: number; back: { e: number; to: number } | null }[] = [{ node: start, i: 0, back: null }];
    seen[start] = true;
    while (stack.length) {
      const top = stack[stack.length - 1];
      if (top.i < adj[top.node].length) {
        const e = adj[top.node][top.i++];
        if (used[e]) continue;
        used[e] = true;
        const out = walk(e, top.node);
        route.push(...out.slice(1));
        const other = edges[e].u === top.node ? edges[e].v : edges[e].u;
        seen[other] = true;
        stack.push({ node: other, i: 0, back: { e, to: top.node } });
      } else {
        stack.pop();
        if (top.back) route.push(...walk(top.back.e, top.node).slice(1));
      }
    }
    if (route.length >= 2) routes.push(route);
  }
  return routes;
}

/** Redwork objects for run objects: one per connected group of lines. */
export function redworkObjects(objs: StitchObject[]): StitchObject[] {
  const first = objs[0];
  const paths: P[][] = [];
  for (const o of objs) for (const p of pathsOf(o.geometry)) paths.push(p.closed ? [...p.points, p.points[0]] : p.points);
  const routes = redworkRoutes(paths);
  const group = routes.length > 1 ? first.group ?? newId('g') : first.group;
  return routes.map((r, i) => ({
    ...first,
    id: newId('o'),
    name: routes.length > 1 ? `Redwork ${i + 1}` : 'Redwork',
    geometry: { kind: 'polyline', points: r.map(([x, y]) => [Math.round(x), Math.round(y)] as Pt) },
    params: { ...first.params, repeats: 1 },
    kept: undefined,
    group,
  }));
}

function dist(a: P, b: P): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1]);
}
function lerp(a: P, b: P, t: number): P {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}
function length(pts: P[]): number {
  let s = 0;
  for (let i = 1; i < pts.length; i++) s += dist(pts[i - 1], pts[i]);
  return s;
}
function projectT(p: P, a: P, b: P): number {
  const vx = b[0] - a[0];
  const vy = b[1] - a[1];
  const l2 = vx * vx + vy * vy;
  return l2 ? ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / l2 : 0;
}
/** Where segments ab and cd cross, as (t on ab, u on cd), ends included. */
function crossing(a: P, b: P, c: P, d: P): [number, number] | null {
  const rx = b[0] - a[0];
  const ry = b[1] - a[1];
  const sx = d[0] - c[0];
  const sy = d[1] - c[1];
  const den = rx * sy - ry * sx;
  if (Math.abs(den) < 1e-9) return null;
  const t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / den;
  const u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / den;
  return t >= 0 && t <= 1 && u >= 0 && u <= 1 ? [t, u] : null;
}
/** The part of a polyline between two positions (segment index + t). */
function slice(pts: P[], from: number, to: number): P[] {
  const at = (x: number): P => {
    const i = Math.min(pts.length - 2, Math.floor(x));
    return lerp(pts[i], pts[i + 1], x - i);
  };
  const out: P[] = [at(from)];
  for (let i = Math.floor(from) + 1; i < to; i++) out.push(pts[i]);
  out.push(at(to));
  return out;
}
