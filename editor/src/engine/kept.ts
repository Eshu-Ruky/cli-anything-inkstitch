/**
 * Kept stitches: a part made editable from a stitch file (for example one our Ink/Stitch
 * engine digitized) remembers the stitches it came from. While its shape, stitch type and
 * settings are unchanged, those stitches are sewn as they are, so making a design editable
 * costs nothing. A part that is only moved or turned keeps them too (moved or turned with it).
 * Any other change (reshaping, resizing, new settings) restitches the part in the studio.
 */
import { CMD, type Geometry, type ObjectParams, type Pt, type RailGeometry, type StitchObject } from '../model/types';

/** How far (0.1 mm) a point may drift from rounding after moves and turns. */
const TOL = 3;

interface Flat {
  pts: Pt[];
  /** Everything that must match exactly: kinds, list lengths, radii. */
  shape: string;
}

function railFlat(g: RailGeometry, pts: Pt[], shape: string[]) {
  if (g.kind === 'circle') {
    pts.push([g.cx, g.cy]);
    shape.push(`c${g.r}`);
  } else {
    pts.push(...g.points);
    shape.push(`l${g.points.length}`);
  }
}

function flatten(g: Geometry): Flat | null {
  const pts: Pt[] = [];
  const shape: string[] = [g.kind];
  switch (g.kind) {
    case 'circle':
      pts.push([g.cx, g.cy]);
      shape.push(`r${g.r}`);
      break;
    case 'polygon':
      pts.push(...g.points);
      shape.push(`${g.points.length}`);
      for (const h of g.holes ?? []) {
        pts.push(...h);
        shape.push(`h${h.length}`);
      }
      break;
    case 'polyline':
      pts.push(...g.points);
      shape.push(`${g.points.length}`);
      break;
    case 'compound':
      for (const p of g.parts) {
        pts.push(...p.points);
        shape.push(`p${p.points.length}`);
        for (const h of p.holes ?? []) {
          pts.push(...h);
          shape.push(`h${h.length}`);
        }
      }
      break;
    case 'satin':
      railFlat(g.railA, pts, shape);
      railFlat(g.railB, pts, shape);
      if (g.rungs === 'auto') shape.push('auto');
      else {
        for (const [a, b] of g.rungs) pts.push(a, b);
        shape.push(`k${g.rungs.length}`);
      }
      break;
    case 'stitches':
      return null;
  }
  return { pts, shape: shape.join(' ') };
}

/** A move and turn that takes `from` onto `to` (within rounding), or null. */
export function rigidFit(from: Pt[], to: Pt[]): { angle: number; map: (p: Pt) => Pt } | null {
  if (from.length !== to.length || !from.length) return null;
  const a0 = from[0];
  const b0 = to[0];
  let j = 0;
  let far = 0;
  for (let i = 1; i < from.length; i++) {
    const d = Math.hypot(from[i][0] - a0[0], from[i][1] - a0[1]);
    if (d > far) {
      far = d;
      j = i;
    }
  }
  let angle = 0;
  if (far > 20) {
    const la = far;
    const lb = Math.hypot(to[j][0] - b0[0], to[j][1] - b0[1]);
    if (Math.abs(la - lb) > TOL) return null;
    angle = Math.atan2(to[j][1] - b0[1], to[j][0] - b0[0]) - Math.atan2(from[j][1] - a0[1], from[j][0] - a0[0]);
  }
  const c = Math.cos(angle);
  const s = Math.sin(angle);
  const exact = (p: Pt): [number, number] => {
    const x = p[0] - a0[0];
    const y = p[1] - a0[1];
    return [b0[0] + x * c - y * s, b0[1] + x * s + y * c];
  };
  for (let i = 0; i < from.length; i++) {
    const [x, y] = exact(from[i]);
    if (Math.abs(x - to[i][0]) > TOL || Math.abs(y - to[i][1]) > TOL) return null;
  }
  return {
    angle,
    map: (p) => {
      const [x, y] = exact(p);
      return [Math.round(x), Math.round(y)];
    },
  };
}

const angleGap = (a: number, b: number) => {
  const d = Math.abs((((a - b) % 180) + 180) % 180);
  return Math.min(d, 180 - d);
};

function sameParams(kept: ObjectParams, now: ObjectParams, turnDeg: number): boolean {
  const { angleDeg: ka, ...krest } = kept;
  const { angleDeg: na, ...nrest } = now;
  if (JSON.stringify(sortKeys(krest)) !== JSON.stringify(sortKeys(nrest))) return false;
  if (ka === undefined || na === undefined) return ka === na;
  return angleGap(ka + turnDeg, na) <= 2;
}

function sortKeys(o: object): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of Object.keys(o).sort()) {
    const v = (o as Record<string, unknown>)[k];
    if (v !== undefined) out[k] = v;
  }
  return out;
}

/** The kept stitches to sew for this part (moved and turned with it), or null to restitch. */
export function keptStitches(o: StitchObject): number[] | null {
  const k = o.kept;
  if (!k || o.text || o.guide || o.type !== k.type || o.geometry.kind === 'stitches') return null;
  const was = flatten(k.geometry);
  const now = flatten(o.geometry);
  if (!was || !now || was.shape !== now.shape) return null;
  const fit = rigidFit(was.pts, now.pts);
  if (!fit) return null;
  // rotateObject turns by +deg on screen = -deg in these (y-down) coordinates.
  const turnDeg = (-fit.angle * 180) / Math.PI;
  if (!sameParams(k.params, o.params, turnDeg)) return null;
  // Underlay and pull compensation change the stitches; ties and trims are handled around them.
  const adv = (a: StitchObject['advanced'] | undefined) => JSON.stringify(sortKeys({ underlay: a?.underlay, pullComp: a?.pullComp }));
  if (adv(k.advanced) !== adv(o.advanced)) return null;
  const data = k.data.slice();
  for (let i = 0; i + 2 < data.length; i += 3) {
    if (data[i + 2] !== CMD.STITCH && data[i + 2] !== CMD.JUMP) continue;
    const [x, y] = fit.map([data[i], data[i + 1]]);
    data[i] = x;
    data[i + 1] = y;
  }
  return data;
}

/** True while a part still sews its kept stitches. */
export const usesKeptStitches = (o: StitchObject) => keptStitches(o) !== null;
