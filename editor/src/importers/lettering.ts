import { parse, type Font, type Glyph } from 'opentype.js';
import { normalizeAreas, offsetAreas } from '../engine/clip';
import type { P } from '../engine/geom';
import { newId } from '../model/project';
import type { Geometry, LetterAdjust, Pt, StitchObject, TextSpec } from '../model/types';
import { BUILTIN_FONTS, fontFileUrl, isGoogleFont } from './fontCatalog';
import { parsePath, simplifyRing } from './svgPath';
import { isUserFont, userFontBytes } from './userFonts';

export interface LetteringFont {
  id: string;
  name: string;
  file: string;
  style: string;
}

/** The bundled fonts (offline). Any Google Font can be used too; see fontCatalog. */
export const LETTERING_FONTS: LetteringFont[] = BUILTIN_FONTS.map((f) => ({
  id: f.id,
  name: f.family,
  file: f.file!,
  style: { geist: 'Sans', oswald: 'Condensed block', 'roboto-slab': 'Slab serif', pacifico: 'Script' }[f.id] ?? 'Sans',
}));

const cache = new Map<string, Promise<Font>>();

/**
 * Load a lettering font's outlines: a bundled TTF, or a Google Font (`gf:<id>`) as TTF from
 * Fontsource. Unknown ids fall back to the first built-in. Works under any Pages base path.
 */
export function loadFont(id: string, fetcher: (url: string) => Promise<ArrayBuffer> = defaultFetch, weight?: number): Promise<Font> {
  const fid = isGoogleFont(id) || isUserFont(id) || BUILTIN_FONTS.some((f) => f.id === id) ? id : BUILTIN_FONTS[0].id;
  const w = isGoogleFont(fid) ? weight ?? 400 : undefined;
  const key = `${fid}@${w ?? ''}`;
  let p = cache.get(key);
  if (!p) {
    p = (isUserFont(fid) ? userFontBytes(fid) : fetcher(fontFileUrl(fid, w))).then((buf) => parse(buf));
    p.catch(() => cache.delete(key));
    cache.set(key, p);
  }
  return p;
}

/** Load the font a text spec asks for. */
export function loadSpecFont(spec: Pick<TextSpec, 'font' | 'weight'>, fetcher?: (url: string) => Promise<ArrayBuffer>): Promise<Font> {
  return loadFont(spec.font, fetcher, spec.weight);
}

/** Vertical metrics (font units) for placing live text over the stitched outline. */
export function fontMetrics(font: Font) {
  return { unitsPerEm: font.unitsPerEm, capHeight: capHeight(font), ascender: font.ascender, descender: font.descender };
}

async function defaultFetch(url: string): Promise<ArrayBuffer> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Could not load font (${res.status})`);
  return res.arrayBuffer();
}

/** Cap height of a font in font units. */
function capHeight(font: Font): number {
  const os2 = (font.tables as Record<string, { sCapHeight?: number } | undefined>).os2;
  if (os2?.sCapHeight) return os2.sCapHeight;
  const h = font.charToGlyph('H').getBoundingBox();
  return h.y2 - h.y1 || font.unitsPerEm * 0.7;
}

/** Baseline-to-baseline distance between lines of lettering (0.1 mm). */
export function lineStep(spec: Pick<TextSpec, 'height' | 'lineSpacing'>): number {
  return spec.lineSpacing ?? Math.round(spec.height * 1.6);
}

/** The lines of a lettering object. Text around a circle or on a spiral is one line. */
export function textLines(spec: Pick<TextSpec, 'content' | 'shape' | 'vertical'>): string[] {
  const lines = spec.content.replace(/\s+$/g, '').split(/\r?\n/).map((l) => l.replace(/\s+$/g, ''));
  // Vertical lettering: every letter on a line of its own (a space leaves a gap).
  if (spec.vertical) return [...lines.join(' ')].map((c) => c.trim());
  return spec.shape ? [lines.join(' ')] : lines;
}

/** The letters of the text in layout order (every line, spaces included), as per-letter changes count them. */
export function textLetters(spec: Pick<TextSpec, 'content' | 'shape' | 'vertical'>): string[] {
  return textLines(spec).flatMap((l) => [...l]);
}

/**
 * Lay out text into outline parts (0.1 mm). The first line's baseline is centered at
 * (spec.x, spec.y); further lines sit below it, aligned left, center or right within the block.
 */
export function layoutText(font: Font, spec: TextSpec): Geometry {
  const lines = textLines(spec);
  if (!lines.some((l) => l.trim())) return { kind: 'compound', parts: [] };
  const fontSize = (spec.height * font.unitsPerEm) / capHeight(font);
  const scale = fontSize / font.unitsPerEm;
  // Horizontal layout of each line with kerning and extra spacing.
  const laid = lines.map((line) => {
    const glyphs = glyphsOf(font, line);
    const xs: number[] = [];
    let x = 0;
    for (let i = 0; i < glyphs.length; i++) {
      xs.push(x);
      x += (glyphs[i].advanceWidth ?? 0) * scale + spec.spacing;
      if (i + 1 < glyphs.length) x += font.getKerningValue(glyphs[i], glyphs[i + 1]) * scale;
    }
    return { glyphs, xs, advance: x, total: glyphs.length ? x - spec.spacing : 0 };
  });
  const widest = Math.max(...laid.map((l) => l.total));
  const step = spec.vertical && spec.lineSpacing === undefined ? Math.round(spec.height * 1.3) : lineStep(spec);
  const shaped = !!(spec.path || spec.arc || spec.shape || (spec.warp && spec.warpAmount !== 0));
  // Slant leans each letter about its baseline (y is negative above it).
  const lean = Math.tan((Math.max(-45, Math.min(45, spec.slant ?? 0)) * Math.PI) / 180);
  const rings: P[][] = [];
  let letterNo = 0;
  laid.forEach((l, li) => {
    // Lines share the block's width: left and right alignment shift the shorter ones.
    const dx = spec.align === 'left' ? (l.total - widest) / 2 : spec.align === 'right' ? (widest - l.total) / 2 : 0;
    const place = placer(spec, l.total, l.advance, dx, li * step);
    l.glyphs.forEach((g, i) => {
      const adj = spec.letters?.[letterNo++] ?? null;
      const d = commandsToPathData(g.getPath(l.xs[i] - l.total / 2, 0, fontSize).commands);
      if (!d) return;
      // One letter moved, sized or turned about its middle, before the baseline shapes it.
      const own = adj ? letterMap(adj, l.xs[i] - l.total / 2 + ((g.advanceWidth ?? 0) * scale) / 2, -spec.height / 2) : null;
      for (const sp of parsePath(d, 0.3)) {
        if (sp.points.length < 3) continue;
        // Straight glyph edges must bend with the baseline, so split them before shaping.
        let pts = shaped || (adj?.rotate ?? 0) !== 0 ? densify(sp.points, 5) : sp.points;
        if (lean) pts = pts.map(([x, y]) => [x - y * lean, y]);
        if (own) pts = pts.map(own);
        rings.push(simplifyRing(pts.map(place), 0.3));
      }
    });
  });
  const outlines = normalizeAreas(rings.map((r) => ({ outer: r, holes: [] })), 'nonzero');
  // Thickness grows (or thins) every stroke by moving the outline half of it on each side.
  // Mitred corners keep the letters' sharp edges.
  const areas = spec.thickness ? offsetAreas(outlines, spec.thickness / 2, false) : outlines;
  // A turned lettering object keeps its text: the outlines turn about the baseline center.
  const rad = (-(spec.rotation ?? 0) * Math.PI) / 180;
  const c = Math.cos(rad);
  const sn = Math.sin(rad);
  const round = (pts: P[]): Pt[] => pts.map(([px, py]) => [Math.round(px * c - py * sn + spec.x), Math.round(px * sn + py * c + spec.y)]);
  return { kind: 'compound', parts: areas.map((a) => ({ points: round(a.outer), holes: a.holes.map(round) })) };
}

/** Move, size and turn one letter about its middle (cx, cy); y is down, turns counter-clockwise. */
function letterMap(a: LetterAdjust, cx: number, cy: number): (p: P) => P {
  const k = a.scale ?? 1;
  const rad = (-(a.rotate ?? 0) * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const dx = a.dx ?? 0;
  const dy = a.dy ?? 0;
  return ([x, y]) => {
    const ux = (x - cx) * k;
    const uy = (y - cy) * k;
    return [cx + ux * c - uy * s + dx, cy + ux * s + uy * c + dy];
  };
}

/**
 * The letters of a line, with the font's ligatures. Some fonts (Oswald, Plus Jakarta Sans) have
 * substitution rules opentype.js can't read and throws on: their letters are set one by one.
 */
function glyphsOf(font: Font, line: string): Glyph[] {
  try {
    return font.stringToGlyphs(line);
  } catch {
    return [...line].map((c) => font.charToGlyph(c));
  }
}

type PathCommand = { type: string; x?: number; y?: number; x1?: number; y1?: number; x2?: number; y2?: number };

/** Build SVG path data from opentype commands (its own toPathData can emit NaN in v2.0). */
export function commandsToPathData(cmds: PathCommand[]): string {
  const n = (v: number | undefined) => (Number.isFinite(v) ? (v as number).toFixed(3) : '0');
  return cmds
    .map((c) => {
      switch (c.type) {
        case 'M':
        case 'L':
          return `${c.type}${n(c.x)} ${n(c.y)}`;
        case 'Q':
          return `Q${n(c.x1)} ${n(c.y1)} ${n(c.x)} ${n(c.y)}`;
        case 'C':
          return `C${n(c.x1)} ${n(c.y1)} ${n(c.x2)} ${n(c.y2)} ${n(c.x)} ${n(c.y)}`;
        case 'Z':
          return 'Z';
        default:
          return '';
      }
    })
    .join('');
}

/** Split segments longer than `max` so a non-linear map keeps them smooth. */
function densify(ring: P[], max: number): P[] {
  const out: P[] = [];
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    out.push(a);
    const n = Math.floor(Math.hypot(b[0] - a[0], b[1] - a[1]) / max);
    for (let k = 1; k <= n; k++) out.push([a[0] + ((b[0] - a[0]) * k) / (n + 1), a[1] + ((b[1] - a[1]) * k) / (n + 1)]);
  }
  return out;
}

/**
 * Envelope warp of straight text. `u` runs 0–1 across the text; y is negative above the
 * baseline, and `h` is the cap height.
 */
export function warpPoint([x, y]: P, u: number, h: number, warp: TextSpec['warp'], amount: number): P {
  const k = amount / 100;
  const sinU = Math.sin(Math.PI * u);
  switch (warp) {
    case 'arch': // top bulges up, baseline stays
      return [x, y * (1 + k * sinU)];
    case 'peak': // top rises to a point in the middle
      return [x, y * (1 + k * (1 - Math.abs(2 * u - 1)))];
    case 'bulge': {
      // grows from the middle line
      const c = -h / 2;
      return [x, c + (y - c) * (1 + k * sinU)];
    }
    case 'pinch': {
      const c = -h / 2;
      return [x, c + (y - c) * (1 - 0.6 * k * sinU)];
    }
    case 'wave':
      return [x, y + 0.5 * k * h * Math.sin(2 * Math.PI * u)];
    case 'rise':
      return [x, y - k * h * u];
    case 'fall': // grows taller towards the left
      return [x, y * (1 + k * (1 - u))];
    case 'valley': // top dips in the middle, baseline stays
      return [x, y * (1 - 0.6 * k * sinU)];
    case 'bridge': {
      // top stays straight, the baseline curves up in the middle
      const top = -h;
      return [x, top + (y - top) * (1 - 0.6 * k * sinU)];
    }
    case 'flag': // two waves along the text
      return [x, y + 0.4 * k * h * Math.sin(4 * Math.PI * u)];
    case 'cone': // narrow top, wide base, like text on a cone
      return [x * (1 - 0.4 * k * (-y / Math.max(1, h))), y];
    default:
      return [x, y];
  }
}

/** Map points of straight, centered text onto the spec's baseline and envelope. */
/**
 * Map a point of one straight, centered line onto its place: warp within the line, move the
 * line by (dx, dy) in the block, then bend the block's baseline (arcs bend lines concentrically).
 */
function placer(spec: TextSpec, total: number, advance: number, dx = 0, dy = 0): (p: P) => P {
  const h = spec.height;
  const warp = spec.warp && (spec.warpAmount ?? 50) !== 0 ? spec.warp : undefined;
  const amount = spec.warpAmount ?? 50;
  const warped = (p: P): P => (warp ? warpPoint(p, total > 0 ? (p[0] + total / 2) / total : 0.5, h, warp, amount) : p);
  const env = (p: P): P => {
    const [x, y] = warped(p);
    return [x + dx, y + dy];
  };
  if (spec.path && spec.path.length >= 2) {
    const along = pathMap(spec.path);
    const drop = spec.pathBelow ? h * 1.15 : 0;
    return (p) => {
      const [x, y] = env(p);
      return along(x, y + drop);
    };
  }
  if (spec.shape === 'circle') {
    // The circle's length is the text's full advance, so the end meets the start.
    const R = Math.max(h, (advance + spec.spacing) / (2 * Math.PI));
    return (p) => bend(env(p), R);
  }
  if (spec.shape === 'spiral') {
    const R0 = Math.max(h * 2, Math.abs(spec.arc) || 300);
    const pitch = h * 1.4;
    return (p) => {
      const [x, y] = env(p);
      // Arc length ≈ ∫ r dt with r = R0 − pitch·t/2π; solve for the angle t at length x + total/2.
      const s = x + total / 2;
      const a = pitch / (4 * Math.PI);
      const disc = R0 * R0 - 4 * a * s;
      const t = disc > 0 ? (R0 - Math.sqrt(disc)) / (2 * a) : R0 / (2 * a);
      const r = R0 - (pitch * t) / (2 * Math.PI) - y;
      const t0 = total / 2 / R0; // center the start of the text at the top
      const ang = t - t0;
      return [r * Math.sin(ang), R0 - r * Math.cos(ang)];
    };
  }
  return (p) => bend(env(p), spec.arc);
}

/**
 * Text on a line: maps (x along, y across; y < 0 is above) onto the line, x = 0 at its middle.
 * The line is resampled and smoothed so hand-drawn wobbles don't kink the letters, and it runs
 * straight on past its ends. Normals are blended between segments so letters don't tear at bends.
 */
export function pathMap(path: readonly (readonly [number, number])[]): (x: number, y: number) => P {
  const raw: P[] = [[path[0][0], path[0][1]]];
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1];
    const b = path[i];
    const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 15));
    for (let k = 1; k <= n; k++) raw.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n]);
  }
  let pts = raw;
  for (let pass = 0; pass < 4; pass++) {
    pts = pts.map((q, i) => (i === 0 || i === pts.length - 1 ? q : ([(pts[i - 1][0] + 2 * q[0] + pts[i + 1][0]) / 4, (pts[i - 1][1] + 2 * q[1] + pts[i + 1][1]) / 4] as P)));
  }
  pts = pts.filter((q, i) => i === 0 || Math.hypot(q[0] - pts[i - 1][0], q[1] - pts[i - 1][1]) > 1e-6);
  if (pts.length < 2) return (x, y) => [path[0][0] + x, path[0][1] + y];
  const S: number[] = [0];
  const T: P[] = [];
  for (let i = 1; i < pts.length; i++) {
    const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    S.push(S[i - 1] + d);
    T.push([(pts[i][0] - pts[i - 1][0]) / d, (pts[i][1] - pts[i - 1][1]) / d]);
  }
  // Tangent at each point: the average of the segments on either side.
  const TP: P[] = pts.map((_, i) => {
    const a = T[Math.max(0, i - 1)];
    const b = T[Math.min(T.length - 1, i)];
    const m: P = [a[0] + b[0], a[1] + b[1]];
    const d = Math.hypot(m[0], m[1]) || 1;
    return [m[0] / d, m[1] / d];
  });
  const L = S[S.length - 1];
  const last = pts.length - 1;
  return (x, y) => {
    const s = L / 2 + x;
    let base: P;
    let t: P;
    if (s <= 0) {
      t = T[0];
      base = [pts[0][0] + t[0] * s, pts[0][1] + t[1] * s];
    } else if (s >= L) {
      t = T[T.length - 1];
      base = [pts[last][0] + t[0] * (s - L), pts[last][1] + t[1] * (s - L)];
    } else {
      let lo = 0;
      let hi = last;
      while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (S[mid] <= s) lo = mid;
        else hi = mid;
      }
      const u = (s - S[lo]) / (S[hi] - S[lo] || 1);
      base = [pts[lo][0] + (pts[hi][0] - pts[lo][0]) * u, pts[lo][1] + (pts[hi][1] - pts[lo][1]) * u];
      const m: P = [TP[lo][0] + (TP[hi][0] - TP[lo][0]) * u, TP[lo][1] + (TP[hi][1] - TP[lo][1]) * u];
      const d = Math.hypot(m[0], m[1]) || 1;
      t = [m[0] / d, m[1] / d];
    }
    // y down on screen: "up" from a left-to-right line is (t.y, -t.x), so y (< 0 above) goes along (-t.y, t.x).
    return [base[0] - t[1] * y, base[1] + t[0] * y];
  };
}

/** Length of a line and the point halfway along it. */
export function pathMiddle(path: readonly (readonly [number, number])[]): P {
  return pathMap(path)(0, 0);
}

/** Map a point of straight text onto an arc of radius |arc| (positive bulges up). */
export function bend([x, y]: P, arc: number): P {
  if (!arc) return [x, y];
  const R = Math.abs(arc);
  const t = x / R;
  if (arc > 0) {
    const r = R - y;
    return [r * Math.sin(t), R - r * Math.cos(t)];
  }
  const r = R + y;
  return [r * Math.sin(t), -R + r * Math.cos(t)];
}

export function defaultTextSpec(x: number, y: number, content = 'Text'): TextSpec {
  return { content, font: 'geist', height: 100, spacing: 0, arc: 0, x, y };
}

export function makeTextObject(spec: TextSpec, geometry: Geometry, thread: string): StitchObject {
  return {
    id: newId('o'),
    name: textObjectName(spec.content),
    type: 'satin',
    thread,
    visible: true,
    locked: false,
    geometry,
    params: {},
    advanced: { underlay: 'inherit', pullComp: 'inherit', tieIn: true, tieOff: true, trimBefore: false, trimAfter: true },
    text: spec,
  };
}

export function textObjectName(content: string): string {
  const c = content.trim().replace(/\s*\n\s*/g, ' ');
  return c ? `“${c.length > 24 ? `${c.slice(0, 24)}…` : c}”` : 'Text';
}
