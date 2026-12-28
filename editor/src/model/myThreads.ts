/**
 * My threads: the spools you own (Hatch "My thread stash", also a custom palette). Kept in
 * this browser. The thread picker can show only these, and a list of thread numbers can be
 * pasted or imported from a spreadsheet (CSV).
 */
import { searchSwatches, swatchesFor, type Swatch } from '../presets/threadPalettes';
import type { ThreadChart } from './types';

export interface MyThread extends Swatch {
  chart: ThreadChart;
}

const KEY = 'tatami.myThreads';

export function loadMyThreads(): MyThread[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(v) ? v.filter((t) => t && typeof t.hex === 'string') : [];
  } catch {
    return [];
  }
}

function save(list: MyThread[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* storage full or blocked: the list just isn't kept */
  }
}

export const myThreadKey = (t: { chart: ThreadChart; code: string | null; hex: string }) => `${t.chart}:${t.code ?? t.hex}`;

export function hasMyThread(t: { chart: ThreadChart; code: string | null; hex: string }): boolean {
  const k = myThreadKey(t);
  return loadMyThreads().some((m) => myThreadKey(m) === k);
}

/** Add or remove one thread; returns the new list. */
export function toggleMyThread(t: MyThread): MyThread[] {
  const k = myThreadKey(t);
  const list = loadMyThreads();
  const next = list.some((m) => myThreadKey(m) === k) ? list.filter((m) => myThreadKey(m) !== k) : [...list, t];
  save(next);
  return next;
}

/**
 * Add thread numbers from pasted text or a CSV: any token that is a thread number in `chart`
 * (exact match) is added. Returns how many were added and which tokens matched nothing.
 */
export function importMyThreads(text: string, chart: ThreadChart): { added: number; unknown: string[] } {
  const card = swatchesFor(chart);
  const byCode = new Map(card.filter((s) => s.code).map((s) => [s.code!.toLowerCase().replace(/^0+(?=\d)/, ''), s]));
  const list = loadMyThreads();
  const keys = new Set(list.map(myThreadKey));
  let added = 0;
  const unknown: string[] = [];
  for (const raw of text.split(/[\s,;]+/)) {
    const tok = raw.trim().replace(/^"|"$/g, '');
    if (!tok || !/\d/.test(tok)) continue;
    const sw = byCode.get(tok.toLowerCase().replace(/^0+(?=\d)/, ''));
    if (!sw) {
      unknown.push(tok);
      continue;
    }
    const t: MyThread = { ...sw, chart };
    if (keys.has(myThreadKey(t))) continue;
    keys.add(myThreadKey(t));
    list.push(t);
    added++;
  }
  save(list);
  return { added, unknown };
}

export { searchSwatches };
