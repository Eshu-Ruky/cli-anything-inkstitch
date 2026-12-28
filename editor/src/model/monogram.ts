/**
 * Monogram ornaments and borders, drawn in code to fit around the letters.
 *
 * Everything is built as real stitch objects: borders are satin columns between two rails (so
 * their width can be changed like any satin), leaves and small shapes are satin on closed
 * shapes, scrolls are tapered satin columns, the laurel stem is a triple run and stars are fills.
 * Units are 0.1 mm, y points down, the letters are centred on the origin.
 */
import { newId } from './project';
import type { Pt, StitchObject } from './types';

export type MonogramOrnament = 'none' | 'laurel' | 'scrolls' | 'diamonds' | 'stars';
export type MonogramBorder = 'none' | 'circle' | 'oval' | 'square' | 'diamond' | 'shield' | 'wavy';

export const MONOGRAM_ORNAMENTS: { value: MonogramOrnament; label: string }[] = [
  { value: 'none', label: 'None' },
  { value: 'laurel', label: 'Laurel wreath' },
  { value: 'scrolls', label: 'Scrolls' },
  { value: 'diamonds', label: 'Diamonds and dots' },
  { value: 'stars', label: 'Stars' },
];

export const MONOGRAM_BORDERS: { value: MonogramBorder; label: string }[] = [
  { value: 'none', label: 'None' },
  { value: 'circle', label: 'Circle' },
  { value: 'oval', label: 'Oval' },
  { value: 'square', label: 'Rounded square' },
  { value: 'diamond', label: 'Diamond' },
  { value: 'shield', label: 'Shield' },
  { value: 'wavy', label: 'Wavy circle' },
];

export interface Box {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

const ADV = { underlay: 'inherit' as const, pullComp: 'inherit' as const, tieIn: true, tieOff: true, trimBefore: false, trimAfter: true };

function make(name: string, type: StitchObject['type'], geometry: StitchObject['geometry'], thread: string, group: string, params: StitchObject['params'] = {}): StitchObject {
  return { id: newId('o'), name, type, thread, group, geometry, visible: true, locked: false, params, advanced: { ...ADV } };
}

const r1 = (p: Pt): Pt => [Math.round(p[0]), Math.round(p[1])];
const mirror = (pts: Pt[]): Pt[] => pts.map(([x, y]) => [-x, y] as Pt);

/** Unit normals (left of travel), averaged at the joins and lengthened at corners. */
function offsetPath(pts: Pt[], d: number, closed: boolean): Pt[] {
  const n = pts.length;
  const seg = (i: number): Pt => {
    const a = pts[i];
    const b = pts[(i + 1) % n];
    const L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    return [-(b[1] - a[1]) / L, (b[0] - a[0]) / L];
  };
  return pts.map((p, i) => {
    const prev = closed ? seg((i - 1 + n) % n) : seg(Math.max(0, i - 1));
    const next = closed || i < n - 1 ? seg(i) : seg(n - 2);
    let nx = prev[0] + next[0];
    let ny = prev[1] + next[1];
    const L = Math.hypot(nx, ny) || 1;
    nx /= L;
    ny /= L;
    const k = Math.max(0.35, nx * next[0] + ny * next[1]);
    return [p[0] + (nx * d) / k, p[1] + (ny * d) / k];
  });
}

/** A satin column of even width along a closed centre line. */
function ringColumn(centre: Pt[], width: number): { railA: Pt[]; railB: Pt[] } {
  const a = offsetPath(centre, width / 2, true).map(r1);
  const b = offsetPath(centre, -width / 2, true).map(r1);
  return { railA: [...a, a[0]], railB: [...b, b[0]] };
}

/** A polygon with rounded corners, sampled about every 2 mm. */
function rounded(corners: Pt[], rad: number): Pt[] {
  const n = corners.length;
  const unit = (from: Pt, to: Pt): Pt => {
    const L = Math.hypot(to[0] - from[0], to[1] - from[1]) || 1;
    return [(to[0] - from[0]) / L, (to[1] - from[1]) / L];
  };
  const radAt = (i: number) => {
    const p = corners[i];
    const a = corners[(i - 1 + n) % n];
    const c = corners[(i + 1) % n];
    return Math.min(rad, Math.hypot(a[0] - p[0], a[1] - p[1]) / 2.2, Math.hypot(c[0] - p[0], c[1] - p[1]) / 2.2);
  };
  const out: Pt[] = [];
  for (let i = 0; i < n; i++) {
    const p = corners[i];
    const ua = unit(p, corners[(i - 1 + n) % n]);
    const uc = unit(p, corners[(i + 1) % n]);
    const r = radAt(i);
    const s: Pt = [p[0] + ua[0] * r, p[1] + ua[1] * r];
    const e: Pt = [p[0] + uc[0] * r, p[1] + uc[1] * r];
    // Quadratic curve through the corner.
    for (let k = 0; k <= 8; k++) {
      const t = k / 8;
      out.push([(1 - t) * (1 - t) * s[0] + 2 * (1 - t) * t * p[0] + t * t * e[0], (1 - t) * (1 - t) * s[1] + 2 * (1 - t) * t * p[1] + t * t * e[1]]);
    }
    // The straight side up to where the next corner's curve starts.
    const j = (i + 1) % n;
    const q = corners[j];
    const ub = unit(q, p);
    const s2: Pt = [q[0] + ub[0] * radAt(j), q[1] + ub[1] * radAt(j)];
    const steps = Math.max(1, Math.floor(Math.hypot(s2[0] - e[0], s2[1] - e[1]) / 20));
    for (let k = 1; k < steps; k++) out.push([e[0] + ((s2[0] - e[0]) * k) / steps, e[1] + ((s2[1] - e[1]) * k) / steps]);
  }
  return out;
}

/**
 * Closed centre lines for each border, fitted around the content's points (letter box corners
 * and ornament outlines) with a gap of pad.
 */
export function borderCentre(kind: MonogramBorder, pts: Pt[], pad: number): Pt[] {
  const b = bounds(pts);
  const cx = (b.minX + b.maxX) / 2;
  const cy = (b.minY + b.maxY) / 2;
  const hw = Math.max(1, (b.maxX - b.minX) / 2);
  const hh = Math.max(1, (b.maxY - b.minY) / 2);
  const maxOf = (f: (dx: number, dy: number) => number) => pts.reduce((m, [x, y]) => Math.max(m, f(x - cx, y - cy)), 0);
  const ell = (rx: number, ry: number, wave = 0, n = 0): Pt[] => {
    const N = Math.max(72, Math.ceil((2 * Math.PI * Math.max(rx, ry)) / 15));
    return Array.from({ length: N }, (_, i) => {
      const t = (i / N) * 2 * Math.PI;
      const w = wave ? 1 + (wave / Math.max(rx, ry)) * Math.cos(n * t) : 1;
      return [cx + rx * w * Math.cos(t), cy + ry * w * Math.sin(t)] as Pt;
    });
  };
  switch (kind) {
    case 'circle': {
      const r = maxOf((dx, dy) => Math.hypot(dx, dy)) + pad;
      return ell(r, r);
    }
    case 'wavy': {
      const amp = Math.max(15, pad * 0.45);
      const r = maxOf((dx, dy) => Math.hypot(dx, dy)) + pad + amp;
      const n = Math.max(12, Math.round((2 * Math.PI * r) / 140));
      return ell(r, r, amp, n);
    }
    case 'oval': {
      // Keep the oval from getting too thin for a wide monogram.
      const ry0 = Math.max(hh, hw * 0.45);
      const s = maxOf((dx, dy) => Math.hypot(dx / hw, dy / ry0));
      return ell(s * hw + pad, s * ry0 + pad);
    }
    case 'square': {
      const s = Math.max(hw, hh);
      const w = hw + (s - hw) * 0.35 + pad;
      const h = hh + (s - hh) * 0.35 + pad;
      return rounded(
        [
          [cx - w, cy - h],
          [cx + w, cy - h],
          [cx + w, cy + h],
          [cx - w, cy + h],
        ],
        Math.min(w, h) * 0.28,
      );
    }
    case 'diamond': {
      const ch = Math.max(hh, hw * 0.5);
      const s = maxOf((dx, dy) => Math.abs(dx) / hw + Math.abs(dy) / ch);
      const a = s * hw + pad * 1.4;
      const c = s * ch + pad * 1.4;
      return rounded(
        [
          [cx, cy - c],
          [cx + a, cy],
          [cx, cy + c],
          [cx - a, cy],
        ],
        Math.min(a, c) * 0.12,
      );
    }
    case 'shield': {
      const w = hw + pad;
      const top = cy - hh - pad * 1.3;
      const side = cy + hh * 0.6 + pad * 0.4;
      const tip = cy + hh + pad + w * 0.6;
      const pts: Pt[] = [];
      // Top edge with a gentle dip, then the sides, then curves in to the point.
      const N = 24;
      for (let i = 0; i <= N; i++) {
        const t = i / N;
        pts.push([cx - w + 2 * w * t, top + Math.sin(Math.PI * t) * pad * 0.5]);
      }
      for (let i = 1; i <= 8; i++) pts.push([cx + w, top + ((side - top) * i) / 8]);
      for (let i = 1; i < N; i++) {
        const t = i / N;
        pts.push([cx + w * (1 - t ** 1.7), side + (tip - side) * t]);
      }
      pts.push([cx, tip]);
      for (let i = N - 1; i >= 1; i--) {
        const t = i / N;
        pts.push([cx - w * (1 - t ** 1.7), side + (tip - side) * t]);
      }
      for (let i = 8; i >= 1; i--) pts.push([cx - w, top + ((side - top) * i) / 8]);
      return pts;
    }
    default:
      return [];
  }
}

/** The border object, a satin ring around the content's points. */
export function monogramBorder(kind: MonogramBorder, pts: Pt[], height: number, thread: string, group: string): StitchObject | null {
  if (kind === 'none' || !pts.length) return null;
  const width = Math.round(Math.min(45, Math.max(25, height * 0.1)));
  const { railA, railB } = ringColumn(borderCentre(kind, pts, borderPad(height) + width / 2), width);
  const name = MONOGRAM_BORDERS.find((b) => b.value === kind)!.label + ' border';
  return make(name, 'satin', { kind: 'satin', railA: { kind: 'polyline', points: railA }, railB: { kind: 'polyline', points: railB }, rungs: 'auto' }, thread, group, {
    shortStitches: true,
    splitAbove: 70,
  });
}

/** A leaf: two curved edges from base to tip. */
function leaf(base: Pt, dir: number, len: number, width: number): Pt[] {
  const N = 10;
  const ux = Math.cos(dir);
  const uy = Math.sin(dir);
  const side = (s: number) =>
    Array.from({ length: N + 1 }, (_, i) => {
      const t = i / N;
      const w = (width / 2) * Math.sin(Math.PI * t) ** 0.9 * (1 - 0.25 * t);
      return [base[0] + ux * len * t - uy * w * s, base[1] + uy * len * t + ux * w * s] as Pt;
    });
  const a = side(1);
  const b = side(-1).reverse();
  return [...a, ...b.slice(1, -1)].map(r1);
}

/** A tapered satin column along a centre line, thickest in the middle. */
function taperedColumn(centre: Pt[], maxW: number, minW: number): { railA: Pt[]; railB: Pt[] } {
  const n = centre.length;
  const wAt = (i: number) => minW + (maxW - minW) * Math.sin((Math.PI * i) / (n - 1)) ** 0.8;
  const up = offsetPath(centre, 1, false).map((p, i) => [p[0] - centre[i][0], p[1] - centre[i][1]]);
  const railA = centre.map((p, i) => r1([p[0] + (up[i][0] * wAt(i)) / 2, p[1] + (up[i][1] * wAt(i)) / 2]));
  const railB = centre.map((p, i) => r1([p[0] - (up[i][0] * wAt(i)) / 2, p[1] - (up[i][1] * wAt(i)) / 2]));
  return { railA, railB };
}

function star(cx: number, cy: number, r: number): Pt[] {
  return Array.from({ length: 10 }, (_, i) => {
    const a = -Math.PI / 2 + (i * Math.PI) / 5;
    const rr = i % 2 ? r * 0.45 : r;
    return r1([cx + rr * Math.cos(a), cy + rr * Math.sin(a)]);
  });
}

function circlePts(cx: number, cy: number, r: number): Pt[] {
  return Array.from({ length: 24 }, (_, i) => r1([cx + r * Math.cos((i / 24) * 2 * Math.PI), cy + r * Math.sin((i / 24) * 2 * Math.PI)]));
}

/**
 * Ornament objects around the letters' box. Left and right are mirror images.
 * Returns the objects and their outline points, so the border can go around them too.
 */
export function monogramOrnaments(kind: MonogramOrnament, letters: Box, height: number, thread: string, group: string): { objects: StitchObject[]; points: Pt[] } {
  const points: Pt[] = [];
  const grow = (pts: Pt[]) => points.push(...pts);
  const hw = (letters.maxX - letters.minX) / 2;
  const hh = (letters.maxY - letters.minY) / 2;
  const cx = (letters.minX + letters.maxX) / 2;
  const cy = (letters.minY + letters.maxY) / 2;
  const gap = Math.round(height * 0.12);
  switch (kind) {
    case 'laurel': {
      // Two branches on an oval, from the bottom up both sides.
      const rx = (hw + gap) * 1.3;
      const ry = (hh + gap) * 1.4;
      const N = 40;
      const a0 = Math.PI / 2 + 0.16;
      const a1 = Math.PI / 2 + 2.35;
      const onArc = (a: number): Pt => [cx + rx * Math.cos(a), cy + ry * Math.sin(a)];
      const left: Pt[] = Array.from({ length: N + 1 }, (_, i) => onArc(a0 + ((a1 - a0) * i) / N));
      // Stem: one line up the left branch, across the bottom and up the right.
      const stem = [...left.slice().reverse(), ...mirror(left)].map(r1);
      const leaves: Pt[][] = [];
      const count = 10;
      const len = Math.max(50, Math.min(rx, ry) * 0.36);
      for (let k = 0; k < count; k++) {
        const t = 0.08 + (0.9 * k) / (count - 1);
        const a = a0 + (a1 - a0) * t;
        const p = onArc(a);
        // Direction of growth along the branch, then out and in alternately.
        const tx = -rx * Math.sin(a);
        const ty = ry * Math.cos(a);
        const dir = Math.atan2(ty, tx);
        const size = len * (1 - 0.35 * t);
        for (const s of [1, -1]) leaves.push(leaf(p, dir + s * 0.55, size, size * 0.46));
      }
      // The top bud of each branch.
      const end = onArc(a1);
      leaves.push(leaf(end, Math.atan2(ry * Math.cos(a1), -rx * Math.sin(a1)), len * 0.6, len * 0.28));
      const all = [...leaves, ...leaves.map(mirror)];
      all.forEach(grow);
      grow(stem);
      return {
        objects: [
          make('Laurel stem', 'run', { kind: 'polyline', points: stem }, thread, group, { runStyle: 'triple' }),
          make('Laurel leaves', 'satin', { kind: 'compound', parts: all.map((points) => ({ points })) }, thread, group, { shortStitches: true }),
        ],
        points,
      };
    }
    case 'scrolls': {
      // An S-curve out from each side, ending in a curl.
      const L = Math.max(150, height * 0.85);
      const amp = hh * 0.35;
      const pts: Pt[] = [];
      const N = 36;
      for (let i = 0; i <= N; i++) {
        const t = i / N;
        pts.push([letters.maxX + gap + L * t, cy - amp * Math.sin(Math.PI * 2 * t) * (1 - 0.3 * t)]);
      }
      // Curl: a spiral turning back over the end.
      const last = pts[pts.length - 1];
      const R = L * 0.24;
      const c: Pt = [last[0], last[1] - R];
      for (let i = 1; i <= 26; i++) {
        const t = i / 26;
        const a = Math.PI / 2 - t * Math.PI * 1.6;
        const rr = R * (1 - 0.45 * t);
        pts.push([c[0] + rr * Math.cos(a), c[1] + rr * Math.sin(a)]);
      }
      const maxW = Math.max(25, height * 0.11);
      const right = taperedColumn(pts.map(r1), maxW, 6);
      const leftCol = { railA: mirror(right.railA), railB: mirror(right.railB) };
      const objs = [leftCol, right].map((col, i) =>
        make(i ? 'Scroll right' : 'Scroll left', 'satin', { kind: 'satin', railA: { kind: 'polyline', points: col.railA }, railB: { kind: 'polyline', points: col.railB }, rungs: 'auto' }, thread, group, {
          shortStitches: true,
        }),
      );
      [right.railA, right.railB, leftCol.railA, leftCol.railB].forEach(grow);
      return { objects: objs, points };
    }
    case 'diamonds': {
      const s = Math.max(30, height * 0.16);
      const dot = Math.max(12, s * 0.32);
      const x1 = letters.maxX + gap + s;
      const x2 = x1 + s + gap * 0.8 + dot;
      const diamond: Pt[] = [r1([x1, cy - s]), r1([x1 + s * 0.7, cy]), r1([x1, cy + s]), r1([x1 - s * 0.7, cy])];
      const d2 = circlePts(x2, cy, dot);
      const parts = [diamond, d2, mirror(diamond), mirror(d2)];
      parts.forEach(grow);
      return { objects: [make('Diamonds', 'satin', { kind: 'compound', parts: parts.map((points) => ({ points })) }, thread, group, { shortStitches: true })], points };
    }
    case 'stars': {
      const r = Math.max(50, height * 0.22);
      const big = star(letters.maxX + gap + r, cy, r);
      const parts = [big, mirror(big)];
      parts.forEach(grow);
      return { objects: [make('Stars', 'tatami', { kind: 'compound', parts: parts.map((points) => ({ points })) }, thread, group, { angleDeg: 45 })], points };
    }
    default:
      return { objects: [], points };
  }
}

/** Space between the letters (and ornaments) and the border's centre line. */
export function borderPad(height: number): number {
  return Math.round(Math.max(30, height * 0.14));
}

export function bounds(pts: Pt[]): Box {
  const b = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  for (const [x, y] of pts) {
    b.minX = Math.min(b.minX, x);
    b.minY = Math.min(b.minY, y);
    b.maxX = Math.max(b.maxX, x);
    b.maxY = Math.max(b.maxY, y);
  }
  return b;
}

/** The corners of a box, as points for fitting a border. */
export function boxCorners(b: Box): Pt[] {
  return [
    [b.minX, b.minY],
    [b.maxX, b.minY],
    [b.maxX, b.maxY],
    [b.minX, b.maxY],
  ];
}

