/**
 * DXF (CAD drawing) import. Reads LINE, LWPOLYLINE, POLYLINE, CIRCLE, ARC, ELLIPSE and SPLINE
 * from the ENTITIES section and turns them into an SVG, so the SVG importer does the rest
 * (sizing, threads, fills and outlines). Closed shapes become fills, open lines become runs.
 * Sizes are kept: the drawing's units ($INSUNITS) say how big it is.
 */

type V = [number, number];
interface Path {
  points: V[];
  closed: boolean;
  color: number;
}

/** AutoCAD colour index, the basic seven; anything else sews in dark grey. */
const ACI: Record<number, string> = {
  1: '#d32f2f',
  2: '#f4c20d',
  3: '#2e7d32',
  4: '#00acc1',
  5: '#1e4fb4',
  6: '#a33ea1',
  7: '#222222',
};

/** Millimetres per drawing unit, from $INSUNITS. Unitless drawings are read as millimetres. */
const UNIT_MM: Record<number, number> = { 1: 25.4, 2: 304.8, 4: 1, 5: 10, 6: 1000, 8: 0.0000254, 9: 0.0254, 10: 914.4 };

function pairs(text: string): [number, string][] {
  const lines = text.split(/\r?\n/);
  const out: [number, string][] = [];
  for (let i = 0; i + 1 < lines.length; i += 2) {
    const code = parseInt(lines[i].trim(), 10);
    if (Number.isNaN(code)) continue;
    out.push([code, lines[i + 1].trim()]);
  }
  return out;
}

function arcPoints(cx: number, cy: number, r: number, a0: number, a1: number): V[] {
  // Angles in degrees, counter-clockwise from a0 to a1.
  let sweep = a1 - a0;
  while (sweep <= 0) sweep += 360;
  const n = Math.max(8, Math.ceil((sweep / 360) * 72));
  const pts: V[] = [];
  for (let i = 0; i <= n; i++) {
    const a = ((a0 + (sweep * i) / n) * Math.PI) / 180;
    pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
  }
  return pts;
}

/** Points along a polyline segment with a bulge (tan of a quarter of the arc's angle). */
function bulgePoints(p: V, q: V, bulge: number): V[] {
  if (!bulge) return [q];
  const theta = 4 * Math.atan(bulge);
  const dx = q[0] - p[0];
  const dy = q[1] - p[1];
  const chord = Math.hypot(dx, dy);
  if (chord < 1e-9) return [q];
  const r = chord / (2 * Math.sin(Math.abs(theta) / 2));
  // Centre: from the chord's middle, along its normal.
  const mx = (p[0] + q[0]) / 2;
  const my = (p[1] + q[1]) / 2;
  const h = r * Math.cos(Math.abs(theta) / 2);
  const side = theta > 0 ? 1 : -1;
  const cx = mx - (side * dy * h) / chord;
  const cy = my + (side * dx * h) / chord;
  const a0 = Math.atan2(p[1] - cy, p[0] - cx);
  const n = Math.max(4, Math.ceil((Math.abs(theta) / (2 * Math.PI)) * 72));
  const pts: V[] = [];
  for (let i = 1; i <= n; i++) {
    const a = a0 + (theta * i) / n;
    pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
  }
  pts[pts.length - 1] = q;
  return pts;
}

function withBulges(verts: V[], bulges: number[], closed: boolean): V[] {
  if (!verts.length) return [];
  const pts: V[] = [verts[0]];
  const last = closed ? verts.length : verts.length - 1;
  for (let i = 0; i < last; i++) pts.push(...bulgePoints(verts[i], verts[(i + 1) % verts.length], bulges[i] ?? 0));
  if (closed) pts.pop();
  return pts;
}

/** Uniform B-spline of the given degree through its control points (clamped knots assumed). */
function splinePoints(ctrl: V[], degree: number, knots: number[]): V[] {
  const n = ctrl.length;
  if (n < 2) return ctrl;
  const p = Math.min(Math.max(degree, 1), n - 1);
  const k = knots.length === n + p + 1 ? knots : [...Array(p + 1).fill(0), ...Array.from({ length: n - p - 1 }, (_, i) => i + 1), ...Array(p + 1).fill(n - p)];
  const lo = k[p];
  const hi = k[n];
  const steps = Math.max(16, n * 8);
  const out: V[] = [];
  for (let s = 0; s <= steps; s++) {
    const t = s === steps ? hi - 1e-9 : lo + ((hi - lo) * s) / steps;
    let span = p;
    while (span < n - 1 && t >= k[span + 1]) span++;
    // de Boor
    const d = Array.from({ length: p + 1 }, (_, j) => [...ctrl[j + span - p]] as V);
    for (let r = 1; r <= p; r++) {
      for (let j = p; j >= r; j--) {
        const i = j + span - p;
        const den = k[i + p - r + 1] - k[i];
        const a = den === 0 ? 0 : (t - k[i]) / den;
        d[j] = [(1 - a) * d[j - 1][0] + a * d[j][0], (1 - a) * d[j - 1][1] + a * d[j][1]];
      }
    }
    out.push(d[p]);
  }
  return out;
}

/** Joins loose LINE segments that meet end to end into longer paths (CAD files often draw that way). */
function chain(segs: Path[], tol: number): Path[] {
  const left = [...segs];
  const out: Path[] = [];
  const near = (a: V, b: V) => Math.abs(a[0] - b[0]) <= tol && Math.abs(a[1] - b[1]) <= tol;
  while (left.length) {
    const cur = left.shift()!;
    const pts = [...cur.points];
    let grew = true;
    while (grew) {
      grew = false;
      for (let i = 0; i < left.length; i++) {
        const s = left[i];
        if (s.color !== cur.color) continue;
        const a = s.points[0];
        const b = s.points[s.points.length - 1];
        const end = pts[pts.length - 1];
        const start = pts[0];
        if (near(end, a)) pts.push(...s.points.slice(1));
        else if (near(end, b)) pts.push(...s.points.slice(0, -1).reverse());
        else if (near(start, b)) pts.unshift(...s.points.slice(0, -1));
        else if (near(start, a)) pts.unshift(...s.points.slice(1).reverse());
        else continue;
        left.splice(i, 1);
        grew = true;
        break;
      }
    }
    const closed = pts.length > 3 && near(pts[0], pts[pts.length - 1]);
    if (closed) pts.pop();
    out.push({ points: pts, closed, color: cur.color });
  }
  return out;
}

export interface DxfDrawing {
  paths: Path[];
  /** Millimetres per drawing unit. */
  unitMm: number;
}

export function parseDxf(text: string): DxfDrawing {
  const ps = pairs(text);
  let unitMm = 1;
  for (let i = 0; i < ps.length - 1; i++) {
    if (ps[i][0] === 9 && ps[i][1] === '$INSUNITS') {
      unitMm = UNIT_MM[parseInt(ps[i + 1][1], 10)] ?? 1;
      break;
    }
  }
  const start = ps.findIndex((p, i) => p[0] === 2 && p[1] === 'ENTITIES' && ps[i - 1]?.[1] === 'SECTION');
  if (start < 0) throw new Error('This DXF has no drawing in it (no ENTITIES section).');

  // Split into entities: each begins at a group code 0.
  const ents: { type: string; g: [number, string][] }[] = [];
  for (let i = start + 1; i < ps.length; i++) {
    const [c, v] = ps[i];
    if (c === 0) {
      if (v === 'ENDSEC') break;
      ents.push({ type: v, g: [] });
    } else ents[ents.length - 1]?.g.push([c, v]);
  }
  const num = (g: [number, string][], code: number, dflt = 0) => {
    const f = g.find((x) => x[0] === code);
    return f ? parseFloat(f[1]) : dflt;
  };
  const all = (g: [number, string][], code: number) => g.filter((x) => x[0] === code).map((x) => parseFloat(x[1]));

  const paths: Path[] = [];
  const lines: Path[] = [];
  for (let e = 0; e < ents.length; e++) {
    const { type, g } = ents[e];
    const color = num(g, 62, 7);
    switch (type) {
      case 'LINE':
        lines.push({ points: [[num(g, 10), num(g, 20)], [num(g, 11), num(g, 21)]], closed: false, color });
        break;
      case 'LWPOLYLINE': {
        const verts: V[] = [];
        const bulges: number[] = [];
        for (const [c, v] of g) {
          if (c === 10) {
            verts.push([parseFloat(v), 0]);
            bulges.push(0);
          } else if (c === 20 && verts.length) verts[verts.length - 1][1] = parseFloat(v);
          else if (c === 42 && verts.length) bulges[bulges.length - 1] = parseFloat(v);
        }
        const closed = (num(g, 70) & 1) === 1;
        if (verts.length >= 2) paths.push({ points: withBulges(verts, bulges, closed), closed, color });
        break;
      }
      case 'POLYLINE': {
        const closed = (num(g, 70) & 1) === 1;
        const verts: V[] = [];
        const bulges: number[] = [];
        while (ents[e + 1]?.type === 'VERTEX') {
          e++;
          const vg = ents[e].g;
          verts.push([num(vg, 10), num(vg, 20)]);
          bulges.push(num(vg, 42));
        }
        if (ents[e + 1]?.type === 'SEQEND') e++;
        if (verts.length >= 2) paths.push({ points: withBulges(verts, bulges, closed), closed, color });
        break;
      }
      case 'CIRCLE': {
        const pts = arcPoints(num(g, 10), num(g, 20), num(g, 40), 0, 360);
        pts.pop();
        paths.push({ points: pts, closed: true, color });
        break;
      }
      case 'ARC':
        lines.push({ points: arcPoints(num(g, 10), num(g, 20), num(g, 40), num(g, 50), num(g, 51)), closed: false, color });
        break;
      case 'ELLIPSE': {
        const cx = num(g, 10);
        const cy = num(g, 20);
        const mx = num(g, 11);
        const my = num(g, 21);
        const ratio = num(g, 40, 1);
        const t0 = num(g, 41, 0);
        let t1 = num(g, 42, Math.PI * 2);
        if (t1 <= t0) t1 += Math.PI * 2;
        const full = Math.abs(t1 - t0 - Math.PI * 2) < 1e-6;
        const n = 72;
        const pts: V[] = [];
        for (let i = 0; i <= n; i++) {
          const t = t0 + ((t1 - t0) * i) / n;
          const c = Math.cos(t);
          const s = Math.sin(t) * ratio;
          pts.push([cx + mx * c - my * s, cy + my * c + mx * s]);
        }
        if (full) pts.pop();
        (full ? paths : lines).push({ points: pts, closed: full, color });
        break;
      }
      case 'SPLINE': {
        const closed = (num(g, 70) & 1) === 1;
        const fx = all(g, 11);
        const fy = all(g, 21);
        let pts: V[];
        if (fx.length >= 2) pts = fx.map((x, i) => [x, fy[i] ?? 0]);
        else {
          const cx = all(g, 10);
          const cy = all(g, 20);
          pts = splinePoints(cx.map((x, i) => [x, cy[i] ?? 0]), num(g, 71, 3), all(g, 40));
        }
        if (pts.length >= 2) (closed ? paths : lines).push({ points: pts, closed, color });
        break;
      }
      default:
        break;
    }
  }
  // Loose segments: join the ones that meet (within a hundredth of a millimetre).
  paths.push(...chain(lines, 0.01 / unitMm));
  if (!paths.length) throw new Error('No lines or shapes found in this DXF.');
  return { paths, unitMm };
}

/** The DXF as an SVG in millimetres (y flipped: CAD draws upwards). */
export function dxfToSvg(text: string): string {
  const { paths, unitMm } = parseDxf(text);
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const p of paths)
    for (const [x, y] of p.points) {
      minX = Math.min(minX, x);
      maxX = Math.max(maxX, x);
      minY = Math.min(minY, y);
      maxY = Math.max(maxY, y);
    }
  const w = Math.max((maxX - minX) * unitMm, 0.1);
  const h = Math.max((maxY - minY) * unitMm, 0.1);
  const f = (n: number) => n.toFixed(3);
  const body = paths
    .map((p) => {
      const d =
        p.points.map(([x, y], i) => `${i ? 'L' : 'M'}${f((x - minX) * unitMm)} ${f((maxY - y) * unitMm)}`).join(' ') + (p.closed ? ' Z' : '');
      const color = ACI[Math.abs(p.color)] ?? '#444444';
      return p.closed ? `<path d="${d}" fill="${color}"/>` : `<path d="${d}" fill="none" stroke="${color}" stroke-width="0.5"/>`;
    })
    .join('\n');
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${f(w)}mm" height="${f(h)}mm" viewBox="0 0 ${f(w)} ${f(h)}">\n${body}\n</svg>`;
}
