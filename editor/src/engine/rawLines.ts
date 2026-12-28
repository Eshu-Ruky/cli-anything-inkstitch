import { CMD } from '../model/types';
import type { P } from './geom';

/** Length of a tie stitch at each end of a line (0.1 mm). */
const TIE = 8;

/**
 * Lines of needle points as a 'stitches' geometry: flat [x, y, cmd, …], the thread cut and the
 * next line tied in between them. Raw stitches get no ties from the plan, so they are made here.
 */
export function rawLines(lines: P[][], tie = true): number[] {
  const data: number[] = [];
  const put = ([x, y]: P, cmd: number) => data.push(Math.round(x), Math.round(y), cmd);
  const lock = (from: P, to: P) => {
    const d = Math.hypot(to[0] - from[0], to[1] - from[1]) || 1;
    const t = Math.min(TIE, d) / d;
    put([from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t], CMD.STITCH);
    put(from, CMD.STITCH);
  };
  for (const pts of lines) {
    if (pts.length < 2) continue;
    if (data.length) put([data[data.length - 3], data[data.length - 2]], CMD.TRIM);
    put(pts[0], CMD.JUMP);
    put(pts[0], CMD.STITCH);
    if (tie) lock(pts[0], pts[1]);
    for (const p of pts.slice(1)) put(p, CMD.STITCH);
    if (tie) lock(pts[pts.length - 1], pts[pts.length - 2]);
  }
  return data;
}
