import type { FillPattern, FillTexture, RunStyle, StitchObject, UnderlayType } from '../model/types';
import { getFabric, type FabricPreset } from '../presets';
import { offsetAreas } from './clip';
import { contourFill } from './contour';
import { CUT_STITCH, cutLines } from './cutwork';
import { fillAreas } from './fill';
import { areasOf, dist, pathsOf, pointInArea, principalAngle, type Area, type P } from './geom';
import { KNOT_SIZE, knotPoints, lineKnots } from './knots';
import { OPEN_PATTERNS, patternFill } from './patterns';
import { runStitches } from './run';
import { prongStitches, styledRun } from './runStyles';
import { strokeColumns } from './skeleton';
import {
  centerLine,
  columnFromPath,
  columnFromRails,
  insetColumn,
  reverseColumn,
  runAlong,
  satinStitches,
  zigzag,
  type Column,
} from './satin';

/** One continuous run of needle points, or a machine stop. */
export type Piece = { pts: P[]; underlay?: boolean } | { stop: true };

export interface ResolvedParams {
  angleDeg: number;
  fillPattern: FillPattern;
  patternSpacing: number;
  randomShift: boolean;
  texture: FillTexture;
  textureSize: number;
  fadeTo: number;
  fadeReverse: boolean;
  puff: boolean;
  trapunto: boolean;
  motif: string;
  motifSize: number;
  ownMotif?: { pts: [number, number][]; aspect: number };
  seed: number;
  rowSpacing: number;
  stitchLength: number;
  repeats: number;
  runStyle: RunStyle;
  styleWidth: number;
  knotSpacing: number;
  cutNeedle: number;
  cutBridges: number;
  cutBridge: number;
  density: number;
  width: number;
  shortStitches: boolean;
  splitAbove: number;
  contourSpacing: number;
  underlay: UnderlayType;
  pullComp: number;
  tieIn: boolean;
  tieOff: boolean;
  trimBefore: boolean;
  trimAfter: boolean;
  stopBefore: boolean;
  minStitch: number;
  pathRepeat: 'none' | 'backtrack' | 'repeat';
  partOrder: 'nearest' | 'ltr' | 'rtl' | 'center';
  satinStyle: 'plain' | 'zigzag' | 's' | 'swirl' | 'fur' | 'merrow';
  autoSpacing: boolean;
  /** Satin spacing at the far end (0.1 mm); 0 = same as density. */
  densityEnd: number;
  underlay2: UnderlayType;
}

/** Fill in defaults from the fabric preset (per-object overrides win). */
export function resolveParams(obj: StitchObject, fabricId: string): ResolvedParams {
  const f: FabricPreset = getFabric(fabricId);
  const p = obj.params ?? {};
  const a = obj.advanced ?? {};
  const isSatin = obj.type === 'satin' || obj.type === 'applique';
  // 3D puff: foam needs dense cover and nothing under it.
  const puff = obj.type === 'satin' && !!p.puff;
  // Open rows: an underlay would show between them.
  const trapunto = obj.type === 'tatami' && !!p.trapunto;
  const cut = obj.type === 'run' && p.runStyle === 'cut';
  const defaultUnderlay: UnderlayType =
    obj.type === 'run' || obj.type === 'stitches' || trapunto || (obj.type === 'tatami' && OPEN_PATTERNS.includes(p.fillPattern ?? 'rows'))
      ? 'none'
      : isSatin
        ? f.satinUnderlay
        : f.fillUnderlay;
  return {
    angleDeg: p.angleDeg ?? 45,
    fillPattern: p.fillPattern ?? 'rows',
    patternSpacing: p.patternSpacing ?? (p.fillPattern === 'motif' ? 10 : p.fillPattern === 'stipple' ? 40 : p.fillPattern === 'x-stitch' ? 25 : p.fillPattern === 'hexagon' || p.fillPattern === 'knots' ? 50 : p.fillPattern === 'ripple' ? 20 : 30),
    motif: p.motif ?? 'wave',
    motifSize: p.motifSize ?? 60,
    ownMotif: p.ownMotif,
    seed: p.seed ?? 1,
    randomShift: p.randomShift ?? false,
    texture: p.texture ?? 'none',
    textureSize: p.textureSize ?? 120,
    fadeTo: p.fadeTo ?? 0,
    fadeReverse: p.fadeReverse ?? false,
    puff,
    trapunto,
    rowSpacing: p.rowSpacing ?? (trapunto ? TRAPUNTO_SPACING : f.rowSpacing),
    stitchLength: cut ? CUT_STITCH : p.stitchLength ?? (obj.type === 'run' ? 25 : obj.type === 'contour' ? 25 : 35),
    repeats: p.repeats ?? 1,
    runStyle: p.runStyle ?? ((p.repeats ?? 1) >= 3 ? 'triple' : 'single'),
    styleWidth: p.styleWidth ?? (p.runStyle === 'candlewick' ? 24 : p.runStyle === 'knot' || p.fillPattern === 'knots' ? KNOT_SIZE : 20),
    knotSpacing: p.knotSpacing ?? 50,
    cutNeedle: p.cutNeedle ?? 1,
    cutBridges: p.cutBridges ?? 0,
    cutBridge: p.cutBridge ?? 15,
    density: p.density ?? (puff ? Math.min(2.5, f.satinDensity) : f.satinDensity),
    width: p.width ?? 30,
    shortStitches: p.shortStitches ?? !puff,
    splitAbove: p.splitAbove ?? 80,
    contourSpacing: p.contourSpacing ?? p.rowSpacing ?? f.rowSpacing,
    underlay: a.underlay === undefined || a.underlay === 'inherit' ? (puff ? 'none' : defaultUnderlay) : a.underlay,
    pullComp: a.pullComp === undefined || a.pullComp === 'inherit' ? (obj.type === 'run' ? 0 : f.pullComp) : a.pullComp,
    // A cutting needle has no thread to tie.
    tieIn: !cut && (a.tieIn ?? true),
    tieOff: !cut && (a.tieOff ?? true),
    trimBefore: a.trimBefore ?? false,
    trimAfter: a.trimAfter ?? false,
    stopBefore: !!a.stopBefore,
    minStitch: a.minStitch ?? 0,
    pathRepeat: p.pathRepeat ?? 'none',
    partOrder: p.partOrder ?? 'nearest',
    satinStyle: p.satinStyle ?? 'plain',
    autoSpacing: !!p.autoSpacing,
    densityEnd: puff ? 0 : p.densityEnd ?? 0,
    underlay2: puff || trapunto ? 'none' : a.underlay2 ?? 'none',
  };
}

/** Row spacing of open rows (trapunto) unless set (0.1 mm). */
export const TRAPUNTO_SPACING = 20;

/** Generate the stitch pieces of one object. Deterministic, no DOM. */
export interface GenerateContext {
  /** Areas sewn later on top of this object (for partial appliqué). */
  coveredBy?: Area[];
  /** The machine holds the design a quarter turn from how it is drawn (Project.hoopTurned). */
  turned?: boolean;
}

export function generateObject(obj: StitchObject, fabricId: string, startNear: P | null, gctx: GenerateContext = {}): Piece[] {
  const r = resolveParams(obj, fabricId);
  const g = obj.geometry;
  if (g.kind === 'stitches') return [];
  const entry = resolveEntry(obj, startNear);

  switch (obj.type) {
    case 'run': {
      const out: Piece[] = [];
      let cur = entry;
      if (r.runStyle === 'knot') {
        // Each knot on its own: a line of thread between them would show.
        for (const path of pathsOf(g)) {
          const at = lineKnots(path.points, path.closed, r.styleWidth, r.knotSpacing);
          if (cur && at.length > 1 && dist(cur, at[at.length - 1]) < dist(cur, at[0])) at.reverse();
          for (const c of at) out.push({ pts: knotPoints(c, r.styleWidth) });
          cur = at[at.length - 1] ?? cur;
        }
        return out;
      }
      if (r.runStyle === 'cut') {
        const left = pathsOf(g).flatMap((path) => cutLines(path.points, path.closed, r.cutNeedle, r.cutBridges, r.cutBridge, gctx.turned));
        while (left.length) {
          const pts = takeNearest(left, (l) => [l[0], l[l.length - 1]], cur);
          if (cur && dist(cur, pts[pts.length - 1]) < dist(cur, pts[0])) pts.reverse();
          out.push({ pts });
          cur = pts[pts.length - 1];
        }
        return out;
      }
      for (const path of pathsOf(g)) {
        let st = styledRun(path.points, path.closed, { style: r.runStyle, stitchLength: r.stitchLength, width: r.styleWidth, knotSpacing: r.knotSpacing, motif: r.motif, motifSize: r.motifSize, ownMotif: r.ownMotif }, cur);
        if (st.length > 1 && r.pathRepeat !== 'none') st = repeatPath(st, r.pathRepeat === 'repeat' ? 3 : 2);
        if (st.length) {
          out.push({ pts: st });
          cur = st[st.length - 1];
        }
      }
      return out;
    }
    case 'tatami':
    case 'contour': {
      const areas = areasOf(g);
      if (!areas.length) return generateObject({ ...obj, type: 'run' }, fabricId, startNear);
      const under = bothUnderlays(areas, r, entry, obj.type === 'tatami' && r.fillPattern === 'rows' ? obj.guide : null);
      const last = lastPoint(under) ?? entry;
      const top =
        obj.type === 'tatami' && r.fillPattern !== 'rows'
          ? patternFill(areas, {
              pattern: r.fillPattern,
              spacing: OPEN_PATTERNS.includes(r.fillPattern) ? r.patternSpacing : r.rowSpacing,
              stitchLen: r.stitchLength,
              angleDeg: r.angleDeg,
              startNear: last,
              motif: r.motif,
              motifSize: r.motifSize,
              ownMotif: r.ownMotif,
              seed: r.seed,
              center: obj.center,
              knotSize: r.styleWidth,
              edgeOnly: r.trapunto,
            })
          : obj.type === 'tatami'
          ? fillAreas(areas, {
              top: true,
              edgeOnly: r.trapunto,
              randomShift: r.randomShift,
              texture: r.texture,
              textureSize: r.textureSize,
              fadeTo: r.fadeTo,
              fadeReverse: r.fadeReverse,
              angleDeg: obj.guide ? 0 : r.angleDeg,
              spacing: r.rowSpacing,
              stitchLen: r.stitchLength,
              pullComp: r.pullComp,
              startNear: last,
              guide: obj.guide,
              carve: obj.carve ?? undefined,
            })
          : contourFill(areas, r.contourSpacing, r.stitchLength, last);
      return [...under, ...top.map((pts) => ({ pts }))];
    }
    case 'satin': {
      if (g.kind === 'satin') return satinColumnPieces(columnFromRails(g.railA, g.railB), r, entry);
      if (g.kind === 'polyline') {
        const path = pathsOf(g)[0];
        if (obj.params.satinCorners === 'lap') {
          // Lapped corners: a column per straight run, each reaching over the corner it meets.
          const out: Piece[] = [];
          let cur = entry;
          for (const leg of lapLegs(path.points, r.width)) {
            out.push(...satinColumnPieces(columnFromPath(leg, false, r.width), r, cur));
            cur = lastPoint(out) ?? cur;
          }
          return out;
        }
        return satinColumnPieces(columnFromPath(path.points, false, r.width), r, entry);
      }
      const areas = areasOf(g);
      if (!areas.length) return [];
      // Satin along the strokes (small lettering): one column per stroke.
      if (obj.params.strokeSatin) {
        const out: Piece[] = [];
        let cur = entry;
        const glyphs = orderParts(areas, r.partOrder);
        while (glyphs.length) {
          const area = r.partOrder === 'nearest' ? takeNearest(glyphs, (a) => a.outer, cur) : glyphs.shift()!;
          const cols = strokeColumns([area], r.pullComp);
          while (cols.length) {
            const col = takeNearest(cols, (c) => [c.a[0], c.a[c.a.length - 1]], cur);
            out.push(...satinColumnPieces(col, { ...r, underlay: r.underlay === 'none' ? 'none' : 'center-run', pullComp: 0 }, cur));
            cur = lastPoint(out) ?? cur;
          }
        }
        if (out.length) return out;
      }
      // Satin on a closed shape: zigzag across each part's short direction (e.g. per glyph).
      const out: Piece[] = [];
      let cur = entry;
      // Nearest part next (letters left to right), so the machine does not jump back and forth.
      const parts = orderParts(areas, r.partOrder);
      while (parts.length) {
        const area = r.partOrder === 'nearest' ? takeNearest(parts, (a) => a.outer, cur) : parts.shift()!;
        const axis = principalAngle(area.outer);
        const angleDeg = -((axis + Math.PI / 2) * 180) / Math.PI;
        const under = bothUnderlays([area], { ...r, angleDeg }, cur);
        const top = fillAreas([area], {
          top: true,
          angleDeg,
          spacing: r.density / 2,
          stitchLen: r.splitAbove,
          pullComp: r.pullComp,
          mode: 'satin',
          splitAbove: r.splitAbove,
          startNear: lastPoint(under) ?? cur,
        });
        out.push(...under, ...top.map((p) => ({ pts: p })));
        cur = lastPoint(out) ?? cur;
      }
      return out;
    }
    case 'applique': {
      const areas = areasOf(g);
      if (!areas.length) return [];
      const out: Piece[] = [];
      const rings = areas.flatMap((a) => [a.outer, ...a.holes]);
      const stops = obj.params.applStops ?? 'both';
      // 1. Placement line, then stop to place the fabric (unless it was laid before sewing).
      if (stops !== 'trim' && stops !== 'none') {
        for (const ring of rings) out.push({ pts: runStitches(ring, true, 25, entry) });
        out.push({ stop: true });
      }
      // 2. Tack-down just inside the outline, then stop to trim the fabric (not for a pre-cut piece).
      const tack = obj.params.tackdown ?? 'run';
      for (const a of offsetAreas(areas, tack === 'zigzag' ? -10 : -5)) {
        for (const ring of [a.outer, ...a.holes]) {
          out.push({ pts: tack === 'zigzag' ? zigzagRing(ring, 15, 20, lastPoint(out) ?? entry) : runStitches(ring, true, 30, lastPoint(out) ?? entry) });
        }
      }
      if (stops === 'both' || stops === 'trim') out.push({ stop: true });
      // 3. Cover the raw edge.
      const cover = obj.params.coverStyle ?? 'satin';
      const over = obj.params.partialCover ? (gctx.coveredBy ?? []) : [];
      for (const ring of rings) {
        if (cover === 'none') break;
        // Partial appliqué: only the stretches of edge that nothing sewn later lies over.
        const spans = over.length ? openSpans(ring, over) : [{ pts: ring, closed: true }];
        for (const span of spans) {
          if (cover === 'satin' || cover === 'zigzag') {
            const col = columnFromPath(span.pts, span.closed, r.width);
            const cr = cover === 'zigzag' ? { ...r, density: Math.max(12, r.density * 3), underlay: 'none' as const } : { ...r, underlay: 'center-run' as const };
            out.push(...satinColumnPieces(col, cr, lastPoint(out)));
          } else {
            // E / V: the base line follows the edge with prongs reaching in over the fabric.
            const base = span.closed ? inwardRing(span.pts, areas) : span.pts;
            out.push({ pts: prongStitches(base, span.closed, 25, r.width, cover, lastPoint(out)) });
          }
        }
      }
      return out;
    }
    default:
      return [];
  }
}

function satinColumnPieces(col: Column, r: ResolvedParams, entry: P | null): Piece[] {
  if (col.a.length < 2) return [];
  let c = col;
  // Start at the end nearest the entry point.
  if (!c.closed && entry) {
    const d0 = Math.hypot(c.a[0][0] - entry[0], c.a[0][1] - entry[1]);
    const d1 = Math.hypot(c.a[c.a.length - 1][0] - entry[0], c.a[c.a.length - 1][1] - entry[1]);
    if (d1 < d0) c = reverseColumn(c);
  }
  const pieces: Piece[] = [];
  let forward = true;
  const pass = (pts: P[]) => {
    pieces.push({ pts, underlay: true });
    forward = !forward;
  };
  const width = columnAvgWidth(c);
  const inset = Math.min(Math.max(4, width * 0.2), width * 0.35);
  const dir = () => (forward ? c : reverseColumn(c));
  const underlay = (u: UnderlayType, second: boolean) => {
    const wants = (t: UnderlayType) => u === t;
    if (width <= 15 || u === 'none') return;
    if (wants('center-run') || (width <= 25 && !second)) {
      pass(runAlong(centerLine(dir()), 25));
    } else if (wants('edge-run') || wants('edge-run+zigzag')) {
      const ins = insetColumn(dir(), inset);
      pass(runAlong(ins.a, 25));
      pass(runAlong([...ins.b].reverse(), 25));
      if (wants('edge-run+zigzag')) pass(zigzag(insetColumn(dir(), inset), 20));
    } else if (wants('zigzag') || wants('tatami') || wants('knock-down') || wants('lattice')) {
      pass(zigzag(insetColumn(dir(), inset), wants('knock-down') ? 30 : 20));
    }
  };
  underlay(r.underlay, false);
  if (r.underlay2 !== r.underlay) underlay(r.underlay2, true);
  const top = satinStitches(dir(), {
    density: r.density,
    pullComp: r.pullComp,
    shortStitches: r.shortStitches && r.satinStyle === 'plain',
    splitAbove: r.splitAbove,
    style: r.puff ? 'plain' : r.satinStyle,
    seed: r.seed,
    autoSpacing: r.autoSpacing,
    densityEnd: r.densityEnd || undefined,
  });
  if (r.puff && !c.closed && top.length > 1) {
    // Closed ends for 3D puff: short stitches along the column at each open end cut the foam
    // there and cover its edge, sewn before (start) and after (end) the satin.
    const d = dir();
    const startCap = puffCap(d.a[0], d.b[0], d.a[Math.min(d.a.length - 1, 8)], d.b[Math.min(d.b.length - 1, 8)], r.density);
    const n = d.a.length - 1;
    const endCap = puffCap(d.b[n], d.a[n], d.b[Math.max(0, n - 8)], d.a[Math.max(0, n - 8)], r.density);
    pieces.push({ pts: [...startCap, ...top, ...endCap] });
  } else {
    pieces.push({ pts: top });
  }
  return pieces;
}

/**
 * A puff cap: across the end edge from `a` to `b`, stitches alternate between the edge and a
 * point about 1.5 mm into the column (toward ia, ib), finishing back on the edge at `b`.
 */
export function puffCap(a: P, b: P, ia: P, ib: P, density: number): P[] {
  const w = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (w < 5) return [];
  const step = Math.max(1, density) / 2;
  const n = Math.max(2, Math.round(w / step));
  const reach = (p: P, q: P): P => {
    const dx = q[0] - p[0];
    const dy = q[1] - p[1];
    const l = Math.hypot(dx, dy) || 1;
    const k = Math.min(15, l) / l;
    return [p[0] + dx * k, p[1] + dy * k];
  };
  const out: P[] = [];
  for (let k = 0; k <= n; k++) {
    const t = k / n;
    const e: P = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    const inner: P = [ia[0] + (ib[0] - ia[0]) * t, ia[1] + (ib[1] - ia[1]) * t];
    out.push(k % 2 === 0 ? e : reach(e, inner));
  }
  out.push(b);
  return out;
}

function columnAvgWidth(c: Column): number {
  let s = 0;
  for (let i = 0; i < c.a.length; i++) s += Math.hypot(c.a[i][0] - c.b[i][0], c.a[i][1] - c.b[i][1]);
  return c.a.length ? s / c.a.length : 0;
}

/** The underlay, then the second underlay if one is set. */
function bothUnderlays(areas: Area[], r: ResolvedParams, entry: P | null, guide?: P[] | null): Piece[] {
  const first = fillUnderlay(areas, r, entry, guide);
  if (r.underlay2 === 'none' || r.underlay2 === r.underlay) return first;
  return [...first, ...fillUnderlay(areas, { ...r, underlay: r.underlay2 }, lastPoint(first) ?? entry, guide)];
}

function fillUnderlay(areas: Area[], r: ResolvedParams, entry: P | null, guide?: P[] | null): Piece[] {
  const out: Piece[] = [];
  const t = r.underlay;
  if (t === 'none') return out;
  let cur = entry;
  const edge = (inset: number) => {
    for (const a of offsetAreas(areas, -inset)) {
      for (const ring of [a.outer, ...a.holes]) {
        if (ring.length < 3) continue;
        const st = runStitches(ring, true, 25, cur);
        out.push({ pts: st, underlay: true });
        cur = st[st.length - 1];
      }
    }
  };
  const rows = (inset: number, spacing: number, mode: 'tatami' | 'satin') => {
    // Negative inset grows the area (knock-down covers slightly past the outline).
    const inner = offsetAreas(areas, -inset);
    const groups = fillAreas(inner, {
      // Underlay rows cross the top rows (for a curved fill, they cross its line).
      angleDeg: (guide ? 0 : r.angleDeg) + 90,
      guide,
      spacing,
      stitchLen: 30,
      mode,
      splitAbove: 70,
      startNear: cur,
    });
    for (const g of groups) out.push({ pts: g, underlay: true });
    const lp = lastPoint(out);
    if (lp) cur = lp;
  };
  switch (t) {
    case 'center-run':
      edge(10);
      break;
    case 'edge-run':
      edge(5);
      break;
    case 'zigzag':
      rows(8, 30, 'satin');
      break;
    case 'edge-run+zigzag':
      edge(5);
      rows(8, 30, 'satin');
      break;
    case 'tatami':
      rows(8, 20, 'tatami');
      break;
    case 'knock-down':
      rows(-10, 25, 'tatami');
      break;
    case 'lattice': {
      // Lace: an edge run plus two crossing passes, so every stitch is tied into a net.
      edge(5);
      for (const turn of [45, -45]) {
        const groups = fillAreas(offsetAreas(areas, -8), { angleDeg: r.angleDeg + turn, spacing: 20, stitchLen: 30, startNear: cur });
        for (const g of groups) out.push({ pts: g, underlay: true });
        const lp = lastPoint(out);
        if (lp) cur = lp;
      }
      break;
    }
  }
  return out;
}

/**
 * Where the object should start sewing: its entry point if set; otherwise, if it has an
 * exit point, the outline point farthest from the exit (so sewing ends near it); else near
 * the previous object's end.
 */
export function resolveEntry(obj: StitchObject, startNear: P | null): P | null {
  if (obj.entry) return [obj.entry[0], obj.entry[1]];
  if (obj.exit && obj.geometry.kind !== 'stitches') {
    const ex: P = [obj.exit[0], obj.exit[1]];
    let best: P | null = null;
    let bd = -1;
    for (const path of pathsOf(obj.geometry)) {
      for (const p of path.points) {
        const d = Math.hypot(p[0] - ex[0], p[1] - ex[1]);
        if (d > bd) {
          bd = d;
          best = p;
        }
      }
    }
    return best ?? startNear;
  }
  return startNear;
}

/** Zigzag along a closed ring: `width` across, `step` along. */
function zigzagRing(ring: P[], width: number, step: number, startNear: P | null): P[] {
  const pts = runStitches(ring, true, step / 2, startNear);
  const out: P[] = [];
  for (let i = 0; i < pts.length; i++) {
    const a = pts[Math.max(0, i - 1)];
    const b = pts[Math.min(pts.length - 1, i + 1)];
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const l = Math.hypot(dx, dy) || 1;
    const s = (i % 2 ? 1 : -1) * (width / 2);
    out.push([pts[i][0] - (dy / l) * s, pts[i][1] + (dx / l) * s]);
  }
  return out;
}

/** The ring, oriented so that "left of travel" (prong side) points into the areas. */
function inwardRing(ring: P[], areas: Area[]): P[] {
  if (ring.length < 3) return ring;
  const a = ring[0];
  const b = ring[1];
  const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const mid: P = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  // prongStitches puts prongs at +perp = (-dy, dx).
  const probe: P = [mid[0] - ((b[1] - a[1]) / l) * 3, mid[1] + ((b[0] - a[0]) / l) * 3];
  return areas.some((ar) => pointInArea(probe, ar)) ? ring : [...ring].reverse();
}

/**
 * A run sewn along its whole length more than once: `times` 2 goes there and back (ending at
 * its start), 3 goes there, back and there again. Turning points are not doubled.
 */
export function repeatPath(pts: P[], times: number): P[] {
  const out = pts.slice();
  for (let i = 1; i < times; i++) {
    const leg = i % 2 === 1 ? pts.slice(0, -1).reverse() : pts.slice(1);
    out.push(...leg);
  }
  return out;
}

/**
 * The parts of a shape (letters of lettering) in a chosen sewing order: left to right, right to
 * left, or from the middle outwards (helps keep caps and curved fabric from shifting).
 * 'nearest' keeps the list as is for nearest-next picking.
 */
export function orderParts(areas: Area[], order: ResolvedParams['partOrder']): Area[] {
  if (order === 'nearest') return areas.slice();
  const mid = (a: Area) => {
    let lo = Infinity;
    let hi = -Infinity;
    for (const [x] of a.outer) {
      if (x < lo) lo = x;
      if (x > hi) hi = x;
    }
    return (lo + hi) / 2;
  };
  const xs = areas.map((a) => ({ a, x: mid(a) }));
  if (order === 'center') {
    const c = (Math.min(...xs.map((v) => v.x)) + Math.max(...xs.map((v) => v.x))) / 2;
    return xs.sort((p, q) => Math.abs(p.x - c) - Math.abs(q.x - c) || p.x - q.x).map((v) => v.a);
  }
  return xs.sort((p, q) => (order === 'ltr' ? p.x - q.x : q.x - p.x)).map((v) => v.a);
}

/** Remove and return the item with a point nearest to `cur` (the leftmost if no position yet). */
export function takeNearest<T>(items: T[], points: (t: T) => P[], cur: P | null): T {
  let bi = 0;
  let bd = Infinity;
  items.forEach((t, i) => {
    for (const p of points(t)) {
      // With no position yet, start at the left (reading order).
      const d = cur ? (p[0] - cur[0]) ** 2 + (p[1] - cur[1]) ** 2 : p[0];
      if (d < bd) [bd, bi] = [d, i];
    }
  });
  return items.splice(bi, 1)[0];
}

export function lastPoint(pieces: Piece[]): P | null {
  for (let i = pieces.length - 1; i >= 0; i--) {
    const p = pieces[i];
    if ('pts' in p && p.pts.length) return p.pts[p.pts.length - 1];
  }
  return null;
}

/**
 * The stretches of a closed ring that lie outside `over` (shapes sewn later on top). A ring
 * entirely outside comes back whole and closed; one entirely covered comes back empty.
 */
export function openSpans(ring: P[], over: Area[]): { pts: P[]; closed: boolean }[] {
  // Points every ~0.5 mm, so a span ends close to where the covering shape begins.
  const dense: P[] = [];
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 5));
    for (let k = 0; k < n; k++) dense.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n]);
  }
  const inside = dense.map((p) => over.some((ar) => pointInArea(p, ar)));
  if (!inside.some(Boolean)) return [{ pts: ring, closed: true }];
  if (inside.every(Boolean)) return [];
  // Start just after a covered point so no span wraps around the ring's start.
  const start = inside.findIndex((v, i) => v && !inside[(i + 1) % inside.length]);
  const spans: { pts: P[]; closed: boolean }[] = [];
  let cur: P[] = [];
  for (let k = 1; k <= dense.length; k++) {
    const i = (start + k) % dense.length;
    if (!inside[i]) cur.push(dense[i]);
    else if (cur.length) {
      // Run a little under the covering shape so no raw edge shows at the joins.
      cur.push(dense[i]);
      if (cur.length >= 3) spans.push({ pts: cur, closed: false });
      cur = [];
    }
  }
  if (cur.length >= 3) spans.push({ pts: cur, closed: false });
  return spans;
}

/**
 * A line cut at its sharp corners (turns over 50 degrees) into legs; each leg reaches half the
 * satin width past the corners it meets, so the next column laps over its end.
 */
export function lapLegs(pts: P[], width: number): P[][] {
  if (pts.length < 3) return [pts];
  const legs: P[][] = [];
  let leg: P[] = [pts[0]];
  for (let i = 1; i < pts.length; i++) {
    leg.push(pts[i]);
    if (i === pts.length - 1) break;
    const a = pts[i - 1];
    const b = pts[i];
    const c = pts[i + 1];
    const t1 = Math.atan2(b[1] - a[1], b[0] - a[0]);
    const t2 = Math.atan2(c[1] - b[1], c[0] - b[0]);
    let turn = Math.abs(t2 - t1);
    if (turn > Math.PI) turn = 2 * Math.PI - turn;
    if (turn > (50 * Math.PI) / 180) {
      legs.push(leg);
      leg = [b];
    }
  }
  legs.push(leg);
  if (legs.length === 1) return legs;
  const reach = width / 2;
  const stretch = (from: P, to: P): P => {
    const d = Math.hypot(to[0] - from[0], to[1] - from[1]) || 1;
    return [to[0] + ((to[0] - from[0]) / d) * reach, to[1] + ((to[1] - from[1]) / d) * reach];
  };
  return legs.map((l, i) => {
    const out = [...l];
    if (i > 0) out[0] = stretch(out[1], out[0]);
    if (i < legs.length - 1) out[out.length - 1] = stretch(out[out.length - 2], out[out.length - 1]);
    return out;
  });
}
