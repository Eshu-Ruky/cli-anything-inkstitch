import type { Project } from '../model/types';
import { geometryBounds, type P } from './geom';

/** Gap between the design and the basting box (0.1 mm). */
export const BASTING_MARGIN = 50;
/** Basting stitches are long and loose so they pull out easily (0.1 mm). */
export const BASTING_STITCH = 50;
/** Keep the box this far inside the hoop edge (0.1 mm). */
const HOOP_CLEARANCE = 30;

/**
 * The basting box: one loop of long running stitches around the design, sewn first to hold
 * the fabric to the stabilizer. Points run clockwise from the top-left corner back to it.
 * Null when it's off or there is nothing to sew around.
 */
export function bastingBox(p: Project): P[] | null {
  if (!p.basting || p.source === 'stitch-file') return null;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const o of p.objects) {
    if (!o.visible) continue;
    const b = geometryBounds(o.geometry);
    if (!b) continue;
    minX = Math.min(minX, b.minX);
    minY = Math.min(minY, b.minY);
    maxX = Math.max(maxX, b.maxX);
    maxY = Math.max(maxY, b.maxY);
  }
  if (!Number.isFinite(minX)) return null;
  const hx = p.hoop.width / 2 - HOOP_CLEARANCE;
  const hy = p.hoop.height / 2 - HOOP_CLEARANCE;
  const x0 = Math.round(Math.max(-hx, minX - BASTING_MARGIN));
  const y0 = Math.round(Math.max(-hy, minY - BASTING_MARGIN));
  const x1 = Math.round(Math.min(hx, maxX + BASTING_MARGIN));
  const y1 = Math.round(Math.min(hy, maxY + BASTING_MARGIN));
  if (x1 - x0 < 20 || y1 - y0 < 20) return null;
  const corners: P[] = [
    [x0, y0],
    [x1, y0],
    [x1, y1],
    [x0, y1],
    [x0, y0],
  ];
  const out: P[] = [corners[0]];
  for (let i = 1; i < corners.length; i++) {
    const [ax, ay] = corners[i - 1];
    const [bx, by] = corners[i];
    const n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / BASTING_STITCH));
    for (let k = 1; k <= n; k++) out.push([Math.round(ax + ((bx - ax) * k) / n), Math.round(ay + ((by - ay) * k) / n)]);
  }
  return out;
}
