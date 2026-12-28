/**
 * Ready-made thread colors to pick from. Brother's and Janome's sets come from the machine file
 * palettes (pyembroidery, MIT). The other brands' colour cards (threadCharts.json: colour,
 * name and thread number) come from the thread palettes the Ink/Stitch project publishes; the
 * colours are screen approximations of the printed cards.
 */
import CHART_DATA from './threadCharts.json';
import { JEF_PALETTE } from '../formats/jefPalette';
import { PEC_PALETTE } from '../formats/pecPalette';
import type { ThreadChart } from '../model/types';

export interface Swatch {
  name: string;
  hex: string;
  /** Thread number in the chart it came from, when the design uses that chart. */
  code: string | null;
}

/** Hue, saturation and lightness (0–1) of a #RRGGBB color. */
function hsl(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  const r = ((n >> 16) & 255) / 255;
  const g = ((n >> 8) & 255) / 255;
  const b = (n & 255) / 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const d = max - min;
  if (d === 0) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1));
  let h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h /= 6;
  if (h < 0) h += 1;
  return [h, s, l];
}

/** Like a printed color card: whites to blacks first, then the rainbow, light to dark per hue. */
export function sortSwatches(list: Swatch[]): Swatch[] {
  const key = (sw: Swatch) => {
    const [h, s, l] = hsl(sw.hex);
    if (s < 0.12 || l > 0.96 || l < 0.06) return [0, 0, 1 - l];
    return [1, Math.floor(h * 12), 1 - l];
  };
  return list
    .map((sw) => ({ sw, k: key(sw) }))
    .sort((a, b) => a.k[0] - b.k[0] || a.k[1] - b.k[1] || a.k[2] - b.k[2])
    .map((x) => x.sw);
}

const BROTHER: Swatch[] = PEC_PALETTE.slice(1)
  .filter((t) => t.name !== 'Applique')
  .map((t) => ({ name: t.name, hex: t.hex.toUpperCase(), code: t.code }));
const JANOME: Swatch[] = JEF_PALETTE.slice(1).map((t) => ({ name: t.name, hex: t.hex.toUpperCase(), code: t.code }));

function unique(list: Swatch[]): Swatch[] {
  const seen = new Set<string>();
  return list.filter((sw) => (seen.has(sw.hex) ? false : (seen.add(sw.hex), true)));
}

const ALL = sortSwatches(unique([...BROTHER, ...JANOME]).map((sw) => ({ ...sw, code: null })));

/** One brand's card, numbered, as a colour card: whites first, then by hue. */
function brandCard(colors: string[]): Swatch[] {
  const seen = new Set<string>();
  const list: Swatch[] = [];
  for (const row of colors) {
    const [hex, name, code] = row.split('|');
    const key = code || hex;
    if (seen.has(key)) continue;
    seen.add(key);
    list.push({ name, hex: `#${hex}`, code: code || null });
  }
  return sortSwatches(list);
}

const BY_CHART: Record<string, Swatch[]> = {
  // The brand's own colors keep their numbers; the other brand's fill in the gaps, unnumbered.
  brother: sortSwatches(unique([...BROTHER, ...JANOME.map((sw) => ({ ...sw, code: null }))])),
  janome: sortSwatches(unique([...JANOME, ...BROTHER.map((sw) => ({ ...sw, code: null }))])),
};
const DATA = CHART_DATA as { id: string; name: string; colors: string[] }[];

/** The colors to offer for a design that uses `chart`, numbered where we know the number. */
export function swatchesFor(chart: ThreadChart): Swatch[] {
  if (!BY_CHART[chart]) {
    const d = DATA.find((c) => c.id === chart);
    BY_CHART[chart] = d ? brandCard(d.colors) : ALL;
  }
  return BY_CHART[chart];
}

/** Perceptual-ish distance between two #RRGGBB colours (weighted RGB, like the tracer's). */
export function colorDistance(a: string, b: string): number {
  const x = parseInt(a.slice(1), 16);
  const y = parseInt(b.slice(1), 16);
  const dr = ((x >> 16) & 255) - ((y >> 16) & 255);
  const dg = ((x >> 8) & 255) - ((y >> 8) & 255);
  const db = (x & 255) - (y & 255);
  return 2 * dr * dr + 4 * dg * dg + 3 * db * db;
}

/** The chart's closest colour to `hex`. */
export function nearestSwatch(hex: string, chart: ThreadChart): Swatch {
  const list = swatchesFor(chart).filter((s) => s.code) as Swatch[];
  const pool = list.length ? list : swatchesFor(chart);
  let best = pool[0];
  let bd = Infinity;
  for (const s of pool) {
    const d = colorDistance(hex.toUpperCase(), s.hex);
    if (d < bd) {
      bd = d;
      best = s;
    }
  }
  return best;
}

/** Swatches whose number starts with, or whose name contains, `q`. */
export function searchSwatches(list: Swatch[], q: string): Swatch[] {
  const t = q.trim().toLowerCase();
  if (!t) return list;
  return list.filter((s) => (s.code ?? '').toLowerCase().startsWith(t) || s.name.toLowerCase().includes(t));
}
