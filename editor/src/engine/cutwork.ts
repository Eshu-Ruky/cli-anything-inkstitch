/**
 * Cutwork needles: small blades that each cut along one range of directions. A cut line is
 * split by direction, so every needle only cuts the bits it can. The machine stops for each
 * needle, because each has its own thread colour.
 */
import { cumulative, dist, pointAt, type P } from './geom';
import { runStitches } from './run';

/**
 * Directions each needle cuts (whole degrees, both ends included; needle 2 runs on past 180).
 * They overlap a little on purpose. These are Ink/Stitch's own four needles:
 * lib/extensions/cutwork_segmentation.py CutworkSegmentation.__init__.
 */
export const CUT_NEEDLES: { start: number; end: number; hex: string }[] = [
  { start: 112, end: 157, hex: '#990000' },
  { start: 158, end: 23, hex: '#e5a50a' },
  { start: 22, end: 68, hex: '#009900' },
  { start: 67, end: 113, hex: '#000099' },
];
/** Cut stitch length (0.1 mm): running_stitch_length_mm 1 in the same extension (_prepare_element). */
export const CUT_STITCH = 10;

/** Direction of a cut as the needles are numbered: CutworkSegmentation._get_angle. */
export function cutAngle(from: P, to: P): number {
  const a = Math.round(((((Math.atan2(from[1] - to[1], from[0] - to[0]) * 180) / Math.PI) % 360) + 360) % 360);
  return a > 180 ? a - 180 : a;
}

/** Whether needle 1 to 4 cuts at this angle: CutworkSegmentation._in_sector. */
export function cuts(needle: number, angle: number): boolean {
  const n = CUT_NEEDLES[needle - 1];
  if (!n) return false;
  return n.start > n.end + 1 ? angle >= n.start || angle <= n.end : angle >= n.start && angle <= n.end;
}

/** A closed line opened at `count` places by `gap`: bridges that hold the piece in the fabric. */
export function leaveBridges(line: P[], closed: boolean, gap: number, count: number): P[][] {
  if (!closed) return [line];
  const ring = [...line, line[0]];
  const cum = cumulative(ring);
  const total = cum[cum.length - 1];
  if (count < 1 || gap * count >= total * 0.8) return [ring];
  const each = total / count;
  // Turned so the seam of the ring lies in the first gap.
  return Array.from({ length: count }, (_, k) => {
    const [a, b] = [k * each + gap / 2, (k + 1) * each - gap / 2];
    return [pointAt(ring, cum, a), ...ring.filter((_, i) => cum[i] > a + 0.01 && cum[i] < b - 0.01), pointAt(ring, cum, b)];
  });
}

/**
 * What one needle cuts of a line, as separate cuts. `turned`: the machine holds the design a
 * quarter turn from how it is drawn (Project.hoopTurned), so its needles do too.
 */
export function cutLines(line: P[], closed: boolean, needle: number, bridges: number, gap: number, turned = false): P[][] {
  const out: P[][] = [];
  for (const chain of leaveBridges(line, closed, gap, bridges)) {
    let cur: P[] = [];
    const flush = () => {
      if (cur.length > 1) out.push(runStitches(cur, false, CUT_STITCH));
      cur = [];
    };
    for (let i = 1; i < chain.length; i++) {
      if (dist(chain[i - 1], chain[i]) < 0.01) continue;
      const angle = (cutAngle(chain[i - 1], chain[i]) + (turned ? 90 : 0)) % 180;
      if (!cuts(needle, angle)) flush();
      else cur.push(...(cur.length ? [chain[i]] : [chain[i - 1], chain[i]]));
    }
    flush();
  }
  return out;
}
