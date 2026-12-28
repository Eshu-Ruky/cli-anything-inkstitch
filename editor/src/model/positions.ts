/**
 * Hoops longer than the machine can sew in one go, which clip on at two or three places
 * (multi-position hoops). The fabric stays hooped and only the hoop moves, so unlike a split
 * into hoopings (model/split.ts) there is nothing to line up: one file for each place.
 */
import { booleanAreas, offsetAreas, strokeAreas } from '../engine/clip';
import { areasOf, geometryBounds, pathsOf, type Area, type P } from '../engine/geom';
import { generatePlan } from '../engine/plan';
import { rawLines } from '../engine/rawLines';
import type { PositionHoop } from '../presets';
import { newId } from './project';
import { objectsBounds, translateObject } from './transform';
import { CMD, type Bounds, type Project, type Pt, type StitchObject } from './types';

/** The pieces of a cut fill overlap by this much on each side, because rows pull in at their ends (0.1 mm). */
const OVERLAP = 15;
/** Neighbouring positions share at least this much of the design (0.1 mm), as the command line tool's do. */
const SHARED = 55;
/** Room for pull compensation at the edge of the field (0.1 mm). */
const EDGE = 5;

export interface Position {
  /** a, b, c from the top of the hoop as the machine holds it. */
  letter: string;
  /** Its centre from the hoop's centre along the hoop's long side, as drawn (0.1 mm). */
  offset: number;
  objects: StitchObject[];
}

export interface PositionPlan {
  axis: 'x' | 'y';
  /** The hoop has to lie on its side for this design. */
  turned: boolean;
  /** The design's centre, which goes in the hoop's centre. */
  center: P;
  positions: Position[];
  /** Objects to look at: cut where they cannot be cut well, or sewn in a different order. */
  check: string[];
}

/** Centres of the hoop's positions from its own centre: the outer two reach its ends. */
export function positionOffsets(h: PositionHoop): number[] {
  const half = (h.height - h.field.height) / 2;
  return Array.from({ length: h.positions }, (_, k) => -half + (2 * half * k) / (h.positions - 1));
}

/** The fewest positions that reach a design `length` long; with the most overlap, then the most central. */
export function pickPositions(offsets: number[], size: number, length: number): number[] {
  let best: number[] = [];
  let score = Infinity;
  for (let mask = 1; mask < 1 << offsets.length; mask++) {
    const c = offsets.map((_, i) => i).filter((i) => mask & (1 << i));
    const [first, last] = [offsets[c[0]], offsets[c[c.length - 1]]];
    if (first - size / 2 > -length / 2 || last + size / 2 < length / 2) continue;
    if (c.some((i, k) => k > 0 && size - (offsets[i] - offsets[c[k - 1]]) < SHARED)) continue;
    const s = c.length * 1e6 + (last - first) + Math.abs(last + first) / 1e4;
    if (s < score) [best, score] = [c, s];
  }
  return best;
}

const footprint = (o: StitchObject): Area[] => {
  const a = areasOf(o.geometry);
  if (a.length) return a;
  return strokeAreas(pathsOf(o.geometry).map((p) => (p.closed ? [...p.points, p.points[0]] : p.points)), o.type === 'satin' ? o.params.width ?? 30 : 6);
};
const toPts = (r: P[]): Pt[] => r.map(([x, y]) => [Math.round(x), Math.round(y)]);
const byShape = (o: StitchObject) =>
  o.type === 'tatami' && (o.params.fillPattern ?? 'rows') === 'rows' && !o.params.fadeTo && !o.guide && areasOf(o.geometry).length > 0;

/** Null when the hoop cannot reach the whole design, even on its side. */
export function planPositions(project: Project, hoop: PositionHoop, turned?: boolean): PositionPlan | null {
  const objs = project.objects.filter((o) => o.visible);
  const B = objectsBounds(objs);
  if (!B) return null;
  if (turned === undefined) return planPositions(project, hoop, false) ?? planPositions(project, hoop, true);
  const axis = turned ? 'x' : 'y';
  const [w, h] = [B.maxX - B.minX, B.maxY - B.minY];
  const [length, across] = turned ? [w, h] : [h, w];
  const size = hoop.field.height - 2 * EDGE;
  if (across > hoop.field.width - 2 * EDGE) return null;
  const offsets = positionOffsets(hoop);
  const used = pickPositions(offsets, size, length);
  if (!used.length) return null;
  const center: P = [Math.round((B.minX + B.maxX) / 2), Math.round((B.minY + B.maxY) / 2)];
  const mid = turned ? center[0] : center[1];
  const span = (b: Bounds): [number, number] => (turned ? [b.minX, b.maxX] : [b.minY, b.maxY]);
  const fields = used.map((k) => [mid + offsets[k] - size / 2, mid + offsets[k] + size / 2]);

  const spans = objs.map((o) => {
    const [lo, hi] = span(geometryBounds(o.geometry) ?? B);
    const pad = o.type === 'satin' && o.geometry.kind === 'polyline' ? (o.params.width ?? 30) / 2 : 0;
    return [lo - pad, hi + pad];
  });
  // Each seam goes where it cuts the fewest objects.
  const seams = fields.slice(1).map(([lo], k) => {
    const [a, b] = [lo + OVERLAP, fields[k][1] - OVERLAP];
    let best = (a + b) / 2;
    let score = Infinity;
    for (let i = 0; i <= 80; i++) {
      const at = a + ((b - a) * i) / 80;
      const s = spans.filter(([p, q]) => p < at && q > at).length + Math.abs(at - (a + b) / 2) / 1e5;
      if (s < score) [best, score] = [at, s];
    }
    return best;
  });
  const bounds = [-1e6, ...seams, 1e6];
  const positions: Position[] = used.map((k) => ({ letter: 'abcdefghi'[turned ? offsets.length - 1 - k : k], offset: offsets[k], objects: [] }));
  const check = new Set<string>();
  const strip = (k: number, grow: number): Area => {
    const [a, b] = [bounds[k] - grow, bounds[k + 1] + grow];
    return { outer: turned ? [[a, -1e5], [b, -1e5], [b, 1e5], [a, 1e5]] : [[-1e5, a], [1e5, a], [1e5, b], [-1e5, b]], holes: [] };
  };
  // What is sewn on top of something must be sewn in the same position as it or a later one.
  const laid: { k: number; area: Area[] }[] = [];
  const under = (area: Area[]) => laid.reduce((m, l) => (l.k > m && offsetAreas(booleanAreas(l.area, area, 'intersection'), -3).length ? l.k : m), 0);
  objs.forEach((o, i) => {
    const area = footprint(o);
    const [lo, hi] = spans[i];
    const from = under(area);
    const fits = fields.map(([a, b], k) => k >= from && lo >= a && hi <= b);
    const home = bounds.findIndex((b, k) => k > 0 && (lo + hi) / 2 <= b) - 1;
    const k = fits[home] ? home : fits.indexOf(true);
    if (k >= 0) {
      positions[k].objects.push(o);
      laid.push({ k, area });
      return;
    }
    if (o.type === 'applique') {
      // Its placing, tacking and covering cannot be shared out.
      check.add(o.id);
      positions[home].objects.push(o);
      laid.push({ k: home, area });
      return;
    }
    const parts = byShape(o) ? null : stitchParts({ ...project, hoopTurned: turned }, o, seams, axis);
    positions.forEach((p, j) => {
      const piece = booleanAreas(area, [strip(j, byShape(o) ? OVERLAP : 0)], 'intersection');
      const cut: StitchObject | null = parts
        ? parts[j].length
          ? { ...o, type: 'stitches', geometry: { kind: 'stitches', data: parts[j] } }
          : null
        : offsetAreas(piece, -2).length
          ? { ...o, geometry: { kind: 'compound', parts: piece.map((a) => ({ points: toPts(a.outer), holes: a.holes.map(toPts) })) } }
          : null;
      if (!cut) return;
      // More than the overlap at a seam lies on something that is only sewn later.
      if (laid.some((l) => l.k > j && offsetAreas(booleanAreas(l.area, piece, 'intersection'), -OVERLAP).length)) check.add(o.id);
      p.objects.push({ ...cut, id: newId('o'), name: `${o.name} (${p.letter})`, text: undefined, kept: undefined });
      laid.push({ k: j, area: piece });
    });
  });
  return { axis, turned, center, positions, check: [...check] };
}

/**
 * The stitches of one object shared out between the positions, each stitch whole, for lines,
 * satin and patterns that would come out different if their shape were cut.
 */
function stitchParts(project: Project, o: StitchObject, seams: number[], axis: 'x' | 'y'): number[][] {
  const plan = generatePlan({ ...project, basting: false, removeHidden: false, objects: [o] });
  const runs: P[][][] = Array.from({ length: seams.length + 1 }, () => []);
  let open = -1;
  for (let i = 1; i < plan.cmds.length; i++) {
    if (plan.cmds[i] !== CMD.STITCH || plan.obj[i] !== 0) {
      open = -1;
      continue;
    }
    const [a, b]: P[] = [[plan.xs[i - 1], plan.ys[i - 1]], [plan.xs[i], plan.ys[i]]];
    const at = axis === 'x' ? (a[0] + b[0]) / 2 : (a[1] + b[1]) / 2;
    const k = seams.filter((s) => at > s).length;
    if (k !== open) runs[k].push([a]);
    runs[k][runs[k].length - 1].push(b);
    open = k;
  }
  // A cutting needle has no thread to tie.
  const tie = !(o.type === 'run' && o.params.runStyle === 'cut');
  return runs.map((lines) => rawLines(lines, tie));
}

/** The project of one position: the middle of the machine's field is the middle of the hoop here. */
export function positionProject(project: Project, plan: PositionPlan, p: Position, hoop: PositionHoop): Project {
  const [dx, dy] = plan.turned ? [plan.center[0] + p.offset, plan.center[1]] : [plan.center[0], plan.center[1] + p.offset];
  const { width, height } = hoop.field;
  return {
    ...project,
    name: `${project.name} (${p.letter})`,
    hoop: { id: `${hoop.id}-${p.letter}`, width: plan.turned ? height : width, height: plan.turned ? width : height },
    hoopTurned: plan.turned || undefined,
    objects: p.objects.map((o) => translateObject(o, -Math.round(dx), -Math.round(dy))),
  };
}

/**
 * How far the stitches of a position lie from the middle of the field, as the machine holds the
 * hoop: right and down are positive (0.1 mm). Machines that centre what they load (PES files do
 * not say where the middle was) need the design moved by this much.
 */
export function shiftOf(bounds: Bounds | null, turned: boolean): P {
  if (!bounds) return [0, 0];
  const [x, y] = [(bounds.minX + bounds.maxX) / 2, (bounds.minY + bounds.maxY) / 2];
  // The machine file is the design turned back a quarter: planToPattern in export/export.ts.
  return turned ? [y, -x] : [x, y];
}

const mm = (v: number) => (Math.abs(v) / 10).toFixed(1).replace(/\.0$/, '');
/** "12 mm down and 3 mm left", or null when it is in the middle. */
export function shiftWords([x, y]: P): string | null {
  const out: string[] = [];
  if (Math.abs(y) >= 1) out.push(`${mm(y)} mm ${y > 0 ? 'down' : 'up'}`);
  if (Math.abs(x) >= 1) out.push(`${mm(x)} mm ${x > 0 ? 'right' : 'left'}`);
  return out.length ? out.join(' and ') : null;
}
