import { hexToRgb, rgbToHex } from '../model/project';
import { underneathStitches } from './underneath';
import { CMD, type Project, type StitchObject, type StitchPlan, type ThreadFinish } from '../model/types';
import { areasOf } from '../engine/geom';
import { getFabric, type FabricPreset } from '../presets';
import { puffSides, PUFF_STEPS } from './puffLook';

type AnyCanvas = HTMLCanvasElement | OffscreenCanvas;
type Ctx2D = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D;

/** A canvas that works on the main thread and in workers. */
export function makeCanvas(width: number, height: number): AnyCanvas | null {
  if (typeof OffscreenCanvas !== 'undefined') return new OffscreenCanvas(width, height);
  if (typeof document === 'undefined') return null;
  const c = document.createElement('canvas');
  c.width = width;
  c.height = height;
  return c;
}

/** World (0.1 mm) → screen: x' = x * scale + ox. */
export interface ViewTransform {
  scale: number;
  ox: number;
  oy: number;
}

const BUCKETS = 8;
const LIGHT = -Math.PI / 4; // light from the top-left

function shade(hex: string, f: number): string {
  const [r, g, b] = hexToRgb(hex);
  if (f >= 1) {
    const t = Math.min(1, f - 1);
    return rgbToHex(r + (255 - r) * t, g + (255 - g) * t, b + (255 - b) * t);
  }
  return rgbToHex(r * f, g * f, b * f);
}

/**
 * Sheen for the realistic view. Dark thread shows a much smaller shine than light thread does,
 * so the lightening is scaled down for dark colors (black letters stitched at different angles
 * stay black, not some grey and some black).
 */
function sheen(hex: string, f: number): string {
  if (f <= 1) return shade(hex, f);
  const [r, g, b] = hexToRgb(hex);
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return shade(hex, 1 + (f - 1) * (0.35 + 0.65 * lum));
}

/**
 * Each finish in the realistic view: the spread between threads turned from and to the light,
 * the strength and width of the highlight, and (metallic) the length of its glints.
 */
const FINISH: Record<ThreadFinish, { dark: number; spread: number; shine: number; core: number; glint?: number[] }> = {
  rayon: { dark: 0.78, spread: 0.42, shine: 0.28, core: 0.3 },
  matte: { dark: 0.9, spread: 0.12, shine: 0.05, core: 0.3 },
  metallic: { dark: 0.6, spread: 0.5, shine: 0.85, core: 0.4, glint: [3, 14] },
};

interface BlockPaths {
  hex: string;
  finish: ThreadFinish;
  /** Per sheen bucket. */
  buckets: Path2D[];
  all: Path2D;
  /** Stitches that show on top of the fabric (tiny ones sink in). */
  shown: Path2D;
  jumps: Path2D;
  points: Path2D;
  /** Across the thread at each needle point along a row: the thread dips into the fabric there. */
  dents: Path2D;
  /** The dents that line up from row to row: carved lines and textures, which read as grooves. */
  grooves: Path2D;
  /** Stitches over 3D puff foam, and their ends that slope to and from the light. */
  raised?: { all: Path2D; lit: Path2D[]; dim: Path2D[] };
  start: number;
  end: number;
}

export interface PathCache {
  plan: StitchPlan;
  blocks: BlockPaths[];
}

/** Thread color of each color block. */
export function blockColors(project: Project, plan: StitchPlan): string[] {
  return plan.colorBlocks.map((id) => project.threads.find((t) => t.id === id)?.hex ?? '#888888');
}

/** Thread finish of each color block. */
function blockFinishes(project: Project, plan: StitchPlan): ThreadFinish[] {
  return plan.colorBlocks.map((id) => project.threads.find((t) => t.id === id)?.finish ?? 'rayon');
}

/** Command index where each color block starts. */
export function blockStarts(plan: StitchPlan): number[] {
  const starts = [0];
  for (let i = 0; i < plan.cmds.length; i++) if (plan.cmds[i] === CMD.COLOR_CHANGE) starts.push(i + 1);
  return starts;
}

/** Stitches shorter than this (0.1 mm) sink into the fabric, so the realistic view leaves them out. */
const SUNK_STITCH = 6;
/** Half the width of the thread (0.1 mm), across which a needle point's dent is drawn. */
const DENT = 2.2;
/** How far along the row the next row's needle point may lie and still read as one line (0.1 mm). */
const GROOVE_REACH = 10;

/**
 * Sort dents into lone ones and grooves. A needle point with another just beside it in the next
 * row is part of a line; ordinary rows are staggered so that this does not happen.
 */
function layDents(marks: number[], dents: Path2D, grooves: Path2D) {
  const cell = (x: number, y: number) => Math.round(x / GROOVE_REACH) * 65536 + Math.round(y / GROOVE_REACH);
  const at = new Map<number, number[]>();
  for (let i = 0; i < marks.length; i += 4) {
    const k = cell(marks[i], marks[i + 1]);
    const list = at.get(k);
    if (list) list.push(i);
    else at.set(k, [i]);
  }
  const linesUp = (i: number): boolean => {
    const [x, y, ax, ay] = [marks[i], marks[i + 1], marks[i + 2], marks[i + 3]];
    for (let cx = -1; cx <= 1; cx++)
      for (let cy = -1; cy <= 1; cy++)
        for (const j of at.get(cell(x + cx * GROOVE_REACH, y + cy * GROOVE_REACH)) ?? []) {
          const [dx, dy] = [marks[j] - x, marks[j + 1] - y];
          const across = Math.abs(dx * ax + dy * ay);
          const along = Math.abs(dx * ay - dy * ax);
          if (across > 2 && across < 6 && along < GROOVE_REACH) return true;
        }
    return false;
  };
  for (let i = 0; i < marks.length; i += 4) {
    const path = linesUp(i) ? grooves : dents;
    path.moveTo(marks[i] - marks[i + 2] * DENT, marks[i + 1] - marks[i + 3] * DENT);
    path.lineTo(marks[i] + marks[i + 2] * DENT, marks[i + 1] + marks[i + 3] * DENT);
  }
}

function buildRange(project: Project, plan: StitchPlan, start: number, end: number, hex: string, finish: ThreadFinish, hidden?: Set<number>, only?: Set<number>, under?: Uint8Array): BlockPaths {
  const buckets = Array.from({ length: BUCKETS }, () => new Path2D());
  const all = new Path2D();
  const shown = new Path2D();
  const jumps = new Path2D();
  const points = new Path2D();
  const dents = new Path2D();
  const grooves = new Path2D();
  const steps = () => Array.from({ length: PUFF_STEPS }, () => new Path2D());
  let raised: BlockPaths['raised'];
  const marks: number[] = []; // x, y, across x, across y of each dent
  const { xs, ys, cmds, obj } = plan;
  for (let i = Math.max(1, start); i < end; i++) {
    const c = cmds[i];
    if (hidden && obj[i] >= 0 && hidden.has(obj[i])) continue;
    if (only && !only.has(obj[i])) continue;
    if (under && under[i]) continue;
    const x0 = xs[i - 1];
    const y0 = ys[i - 1];
    const x1 = xs[i];
    const y1 = ys[i];
    if (c === CMD.STITCH) {
      if (x0 === x1 && y0 === y1) continue;
      all.moveTo(x0, y0);
      all.lineTo(x1, y1);
      points.rect(x1 - 1.5, y1 - 1.5, 3, 3);
      // Stitches this tiny sink into the fabric: the realistic view leaves them out.
      if (Math.hypot(x1 - x0, y1 - y0) < SUNK_STITCH) continue;
      shown.moveTo(x0, y0);
      shown.lineTo(x1, y1);
      const o = project.objects[obj[i]];
      if (o?.type === 'satin' && o.params.puff) {
        raised ??= { all: new Path2D(), lit: steps(), dim: steps() };
        raised.all.moveTo(x0, y0);
        raised.all.lineTo(x1, y1);
        for (const s of puffSides(plan, i)) {
          const path = (s.light > 0 ? raised.lit : raised.dim)[s.step];
          path.moveTo(s.x0, s.y0);
          path.lineTo(s.x1, s.y1);
        }
      }
      const a = Math.atan2(y1 - y0, x1 - x0);
      // Sheen: stitches facing the light read brighter.
      const k = Math.min(BUCKETS - 1, Math.floor((Math.abs(Math.cos(a - LIGHT)) * BUCKETS)));
      buckets[k].moveTo(x0, y0);
      buckets[k].lineTo(x1, y1);
      // A needle point with the row going straight on.
      if (i + 1 < end && cmds[i + 1] === CMD.STITCH && !(under && under[i + 1])) {
        const len = Math.hypot(x1 - x0, y1 - y0);
        const [nx, ny] = [xs[i + 1] - x1, ys[i + 1] - y1];
        const next = Math.hypot(nx, ny);
        if (next >= SUNK_STITCH && ((x1 - x0) * nx + (y1 - y0) * ny) / (len * next) > 0.97) {
          marks.push(x1, y1, -(y1 - y0) / len, (x1 - x0) / len);
        }
      }
    } else if (c === CMD.JUMP) {
      jumps.moveTo(x0, y0);
      jumps.lineTo(x1, y1);
    }
  }
  layDents(marks, dents, grooves);
  return { hex, finish, buckets, all, shown, jumps, points, dents, grooves, raised, start, end };
}

/**
 * `hidden` holds object indexes to leave out (e.g. text being edited in place);
 * `only` keeps just those objects (e.g. the ones being dragged);
 * `hideUnderneath` leaves out stitches that later stitching covers (underlay, travel).
 */
export function buildPathCache(project: Project, plan: StitchPlan, hidden?: Set<number>, only?: Set<number>, hideUnderneath = false): PathCache {
  const colors = blockColors(project, plan);
  const finishes = blockFinishes(project, plan);
  const starts = blockStarts(plan);
  const under = hideUnderneath ? underneathStitches(plan) : undefined;
  const blocks = starts.map((s, i) => buildRange(project, plan, s, i + 1 < starts.length ? starts[i + 1] : plan.cmds.length, colors[i] ?? '#888888', finishes[i] ?? 'rayon', hidden, only, under));
  return { plan, blocks };
}

export type StitchStyle = 'realistic' | 'stitches';

/** Draw cached blocks in sewing order. Context must already have the world transform applied. */
export function drawBlocks(ctx: Ctx2D, blocks: BlockPaths[], style: StitchStyle, pxPerUnit: number) {
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  if (style === 'stitches') {
    const lw = 1 / pxPerUnit;
    for (const b of blocks) {
      ctx.strokeStyle = b.hex;
      ctx.lineWidth = Math.max(lw, 1.2);
      ctx.globalAlpha = 1;
      ctx.stroke(b.all);
      if (pxPerUnit > 0.6) {
        ctx.fillStyle = shade(b.hex, 1.4);
        ctx.fill(b.points);
      }
      ctx.setLineDash([4 / pxPerUnit, 3 / pxPerUnit]);
      ctx.strokeStyle = 'rgba(160,161,168,.55)';
      ctx.lineWidth = lw;
      ctx.stroke(b.jumps);
      ctx.setLineDash([]);
    }
    return;
  }
  // Realistic: ~0.4 mm thread with a soft shadow, sheen and a highlight core.
  const w = 4.2;
  for (const b of blocks) {
    const f = FINISH[b.finish] ?? FINISH.rayon;
    if (b.raised) {
      // Foam lifts these stitches, so they throw a shadow down and to the right.
      for (const [dx, dy, a] of [[6, 7, 0.2], [11, 13, 0.16]]) {
        ctx.save();
        ctx.translate(dx, dy);
        ctx.strokeStyle = `rgba(0,0,0,${a})`;
        ctx.lineWidth = w * 1.6;
        ctx.stroke(b.raised.all);
        ctx.restore();
      }
    }
    ctx.save();
    ctx.translate(0.6, 1);
    ctx.strokeStyle = 'rgba(0,0,0,.28)';
    ctx.lineWidth = w * 1.25;
    ctx.stroke(b.shown);
    ctx.restore();
    for (let k = 0; k < BUCKETS; k++) {
      ctx.strokeStyle = sheen(b.hex, f.dark + (k / (BUCKETS - 1)) * f.spread);
      ctx.lineWidth = w;
      ctx.stroke(b.buckets[k]);
    }
    ctx.save();
    ctx.translate(-0.4, -0.5);
    ctx.globalAlpha = f.shine;
    ctx.strokeStyle = sheen(b.hex, 1.55);
    ctx.lineWidth = w * f.core;
    if (f.glint) ctx.setLineDash(f.glint);
    for (let k = BUCKETS / 2; k < BUCKETS; k++) ctx.stroke(b.buckets[k]);
    ctx.restore();
    // Dents are shaded; on dark thread a shadow would not show, so the light catches them instead.
    const [r, g, bl] = hexToRgb(b.hex);
    const dark = 0.2126 * r + 0.7152 * g + 0.0722 * bl < 60;
    ctx.lineWidth = 1.4;
    ctx.strokeStyle = dark ? 'rgba(255,255,255,.07)' : 'rgba(0,0,0,.09)';
    ctx.stroke(b.dents);
    ctx.lineWidth = 2.2;
    ctx.strokeStyle = dark ? 'rgba(255,255,255,.3)' : 'rgba(0,0,0,.34)';
    ctx.stroke(b.grooves);
    if (b.raised) {
      // The column is round: the side facing the light is bright, the far side falls into shade.
      ctx.lineWidth = w * 1.1;
      for (let k = 0; k < PUFF_STEPS; k++) {
        const t = (k + 1) / PUFF_STEPS;
        ctx.strokeStyle = `rgba(255,255,255,${(dark ? 0.1 : 0.22) * t})`;
        ctx.stroke(b.raised.lit[k]);
        ctx.strokeStyle = `rgba(0,0,0,${0.3 * t})`;
        ctx.stroke(b.raised.dim[k]);
      }
    }
  }
}

/** Blocks needed to show the first `n` commands (for the simulator). */
export function partialBlocks(project: Project, cache: PathCache, n: number): BlockPaths[] {
  const out: BlockPaths[] = [];
  for (const b of cache.blocks) {
    if (b.end <= n) out.push(b);
    else if (b.start < n) {
      out.push(buildRange(project, cache.plan, b.start, n, b.hex, b.finish));
      break;
    } else break;
  }
  return out;
}

/* ---------- Fabric textures ---------- */

const patternCache = new Map<string, AnyCanvas>();

/** A small tile in canvas pixels representing ~4 mm of fabric. */
export function fabricTile(f: FabricPreset): AnyCanvas | null {
  const hit = patternCache.get(f.id);
  if (hit) return hit;
  const s = 40; // 40 px tile = 4 mm at 1 px per 0.1 mm
  const c = makeCanvas(s, s);
  if (!c) return null;
  const g = c.getContext('2d') as Ctx2D | null;
  if (!g) return null;
  g.fillStyle = f.color;
  g.fillRect(0, 0, s, s);
  g.strokeStyle = f.weave;
  g.fillStyle = f.weave;
  g.lineWidth = 2;
  switch (f.texture) {
    case 'twill':
    case 'denim':
      g.lineWidth = f.texture === 'denim' ? 3 : 2.5;
      for (let i = -s; i < s * 2; i += 8) {
        g.beginPath();
        g.moveTo(i, s);
        g.lineTo(i + s, 0);
        g.stroke();
      }
      if (f.texture === 'denim') {
        g.strokeStyle = 'rgba(255,255,255,.12)';
        g.lineWidth = 1;
        for (let i = -s; i < s * 2; i += 8) {
          g.beginPath();
          g.moveTo(i + 3, s);
          g.lineTo(i + 3 + s, 0);
          g.stroke();
        }
      }
      break;
    case 'plain':
    case 'canvas':
      g.globalAlpha = f.texture === 'canvas' ? 0.7 : 0.5;
      for (let i = 0; i < s; i += f.texture === 'canvas' ? 8 : 5) {
        g.fillRect(0, i, s, f.texture === 'canvas' ? 3 : 1.5);
        g.fillRect(i, 0, f.texture === 'canvas' ? 3 : 1.5, s);
      }
      break;
    case 'knit':
      g.globalAlpha = 0.7;
      for (let i = 0; i < s; i += 6) g.fillRect(i, 0, 3, s);
      break;
    case 'fleece':
    case 'terry':
      g.fillStyle = f.texture === 'fleece' ? 'rgba(255,255,255,.16)' : 'rgba(0,0,0,.1)';
      for (let y = 2; y < s; y += 5) for (let x = (y % 10 === 2 ? 2 : 4.5); x < s; x += 5) g.fillRect(x, y, 2, 2);
      break;
    case 'felt':
      break;
  }
  patternCache.set(f.id, c);
  return c;
}

/** Fill a path with the fabric texture in world space (scale = px per 0.1 mm). */
export function fillFabric(ctx: Ctx2D, fabricId: string, shape: Path2D | null, scale: number) {
  const f = getFabric(fabricId);
  const tile = fabricTile(f);
  ctx.fillStyle = f.color;
  if (shape) ctx.fill(shape);
  else ctx.fillRect(-1e5, -1e5, 2e5, 2e5);
  if (!tile) return;
  const pat = ctx.createPattern(tile, 'repeat');
  if (!pat) return;
  // Tiles are authored at 1 px per world unit; keep weave readable when zoomed out.
  const k = scale < 0.5 ? 0.5 / scale : 1;
  pat.setTransform?.(new DOMMatrix([k, 0, 0, k, 0, 0]));
  ctx.fillStyle = pat;
  if (shape) ctx.fill(shape);
  else ctx.fillRect(-1e5, -1e5, 2e5, 2e5);
}

/* ---------- Thumbnails ---------- */

/** Draw a realistic thumbnail of the design on its fabric (4:3) into a new canvas. */
export function drawThumbnail(project: Project, plan: StitchPlan, width = 400, height = 300): AnyCanvas | null {
  const c = makeCanvas(width, height);
  const ctx = c?.getContext('2d') as Ctx2D | null | undefined;
  if (!c || !ctx) return null;
  const b = plan.bounds ?? { minX: -300, minY: -300, maxX: 300, maxY: 300 };
  const w = Math.max(b.maxX - b.minX, 100);
  const h = Math.max(b.maxY - b.minY, 100);
  const scale = Math.min((width * 0.7) / w, (height * 0.7) / h);
  const cx = (b.minX + b.maxX) / 2;
  const cy = (b.minY + b.maxY) / 2;
  ctx.setTransform(scale, 0, 0, scale, width / 2 - cx * scale, height / 2 - cy * scale);
  fillFabric(ctx, project.fabricPreset, null, scale);
  const style = scale < 0.6 && project.source === 'stitch-file' ? 'stitches' : 'realistic';
  drawBlocks(ctx, buildPathCache(project, plan, undefined, undefined, style === 'realistic').blocks, style, scale);
  return c;
}

/** Thumbnail as a PNG data URL; works in workers (OffscreenCanvas) and on the main thread. */
export async function renderThumbnail(project: Project, plan: StitchPlan, width = 400, height = 300): Promise<string | undefined> {
  try {
    const c = drawThumbnail(project, plan, width, height);
    if (!c) return undefined;
    if ('convertToBlob' in c) {
      const blob = await c.convertToBlob({ type: 'image/png' });
      return await new Promise<string>((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result));
        r.onerror = () => reject(r.error);
        r.readAsDataURL(blob);
      });
    }
    return c.toDataURL('image/png');
  } catch {
    return undefined;
  }
}

/**
 * The design alone, realistic threads on a transparent background, at `pxPerMm`.
 * Returns the PNG data URL and the design's size in mm (from the stitch bounds).
 */
export function designImage(project: Project, plan: StitchPlan, pxPerMm = 8): { url: string; wMm: number; hMm: number } | null {
  const b = plan.bounds;
  if (!b || typeof document === 'undefined') return null;
  const pad = 10; // 1 mm, so shadows are not cut off
  const scale = pxPerMm / 10;
  const w = Math.ceil((b.maxX - b.minX + 2 * pad) * scale);
  const h = Math.ceil((b.maxY - b.minY + 2 * pad) * scale);
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');
  if (!ctx) return null;
  ctx.setTransform(scale, 0, 0, scale, (pad - b.minX) * scale, (pad - b.minY) * scale);
  drawBlocks(ctx, buildPathCache(project, plan, undefined, undefined, true).blocks, 'realistic', scale);
  return { url: c.toDataURL('image/png'), wMm: (b.maxX - b.minX + 2 * pad) / 10, hMm: (b.maxY - b.minY + 2 * pad) / 10 };
}

/**
 * Appliqué fabric pieces that have a fabric colour, drawn under the stitches (world space).
 * The sewing view shows the colour flat; the realistic view adds a soft edge shadow.
 */
export function drawAppliqueFabric(ctx: Ctx2D, objects: StitchObject[], realistic: boolean) {
  for (const o of objects) {
    if (!o.visible || o.type !== 'applique' || !o.params.fabricColor) continue;
    const path = new Path2D();
    for (const a of areasOf(o.geometry)) {
      for (const ring of [a.outer, ...a.holes]) {
        ring.forEach(([x, y], i) => (i ? path.lineTo(x, y) : path.moveTo(x, y)));
        path.closePath();
      }
    }
    ctx.save();
    if (realistic) {
      ctx.shadowColor = 'rgba(0,0,0,.25)';
      ctx.shadowBlur = 6;
      ctx.shadowOffsetY = 2;
    } else {
      ctx.globalAlpha = 0.55;
    }
    ctx.fillStyle = o.params.fabricColor;
    ctx.fill(path, 'evenodd');
    ctx.restore();
  }
}
