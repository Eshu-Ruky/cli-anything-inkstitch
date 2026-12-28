import { CMD, type StitchPlan } from '../model/types';

/** Needle points per square millimetre over the design, on a 1 mm grid. */
export interface DensityGrid {
  /** Grid origin (0.1 mm) and size in cells. */
  x0: number;
  y0: number;
  cols: number;
  rows: number;
  /** Penetrations per mm² in each cell, smoothed over its neighbours. */
  values: Float32Array;
  max: number;
}

const CELL = 10; // 1 mm

export function densityGrid(plan: StitchPlan): DensityGrid | null {
  const b = plan.bounds;
  if (!b) return null;
  const x0 = Math.floor(b.minX / CELL) * CELL - CELL;
  const y0 = Math.floor(b.minY / CELL) * CELL - CELL;
  const cols = Math.ceil((b.maxX - x0) / CELL) + 2;
  const rows = Math.ceil((b.maxY - y0) / CELL) + 2;
  const raw = new Float32Array(cols * rows);
  for (let i = 0; i < plan.cmds.length; i++) {
    if (plan.cmds[i] !== CMD.STITCH) continue;
    const c = Math.floor((plan.xs[i] - x0) / CELL);
    const r = Math.floor((plan.ys[i] - y0) / CELL);
    if (c >= 0 && r >= 0 && c < cols && r < rows) raw[r * cols + c]++;
  }
  // 3×3 average, so single cells on a row boundary don't flicker.
  const values = new Float32Array(cols * rows);
  let max = 0;
  for (let r = 0; r < rows; r++)
    for (let c = 0; c < cols; c++) {
      let sum = 0;
      let n = 0;
      for (let dr = -1; dr <= 1; dr++)
        for (let dc = -1; dc <= 1; dc++) {
          const rr = r + dr;
          const cc = c + dc;
          if (rr < 0 || cc < 0 || rr >= rows || cc >= cols) continue;
          sum += raw[rr * cols + cc] * (dr === 0 && dc === 0 ? 2 : 1);
          n += dr === 0 && dc === 0 ? 2 : 1;
        }
      // Cells with no needle points stay empty (fabric shows through).
      const v = raw[r * cols + c] ? sum / n : 0;
      values[r * cols + c] = v;
      if (v > max) max = v;
    }
  return { x0, y0, cols, rows, values, max };
}

/** Colour for a density (penetrations per mm²): blue light, green right, orange heavy, red too dense. */
export const DENSITY_STOPS: { at: number; rgb: [number, number, number]; label: string }[] = [
  { at: 0.5, rgb: [70, 130, 220], label: 'Light' },
  { at: 3, rgb: [60, 180, 110], label: 'Normal' },
  { at: 6, rgb: [240, 160, 40], label: 'Heavy' },
  { at: 10, rgb: [215, 40, 40], label: 'Too dense' },
];

export function densityColor(v: number): [number, number, number] {
  const s = DENSITY_STOPS;
  if (v <= s[0].at) return s[0].rgb;
  for (let i = 1; i < s.length; i++) {
    if (v <= s[i].at) {
      const t = (v - s[i - 1].at) / (s[i].at - s[i - 1].at);
      return s[i - 1].rgb.map((a, k) => Math.round(a + (s[i].rgb[k] - a) * t)) as [number, number, number];
    }
  }
  return s[s.length - 1].rgb;
}

/** Share of the stitched area (cells with stitches) at or above "too dense". */
export function tooDenseShare(g: DensityGrid): number {
  let n = 0;
  let hot = 0;
  for (const v of g.values) {
    if (!v) continue;
    n++;
    if (v >= DENSITY_STOPS[DENSITY_STOPS.length - 1].at) hot++;
  }
  return n ? hot / n : 0;
}
