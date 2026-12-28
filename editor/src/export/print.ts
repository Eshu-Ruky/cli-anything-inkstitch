/**
 * Things to print or keep beside the machine: the sewing order for the worksheet, a life-size
 * placement template (PDF at 1:1 with center marks) and a picture of the stitched design.
 * None of these is a machine file, so they are free like editing.
 */
import type { Project, StitchPlan, StitchType } from '../model/types';
import { fmtInt, fmtLen } from '../model/units';

const TYPE_NAMES: Record<StitchType, string> = {
  run: 'Run',
  satin: 'Satin',
  tatami: 'Tatami fill',
  contour: 'Contour fill',
  applique: 'Appliqué',
  stitches: 'Stitches',
};

export interface OrderRow {
  /** 1-based place in the sewing order. */
  n: number;
  /** 1-based color stop (changes when the thread changes). */
  color: number;
  name: string;
  type: string;
  thread: string;
  hex: string;
  stitches: number;
}

/** Every object that sews, in sewing order, with the color stop it belongs to. */
export function sewingOrder(project: Project, plan: StitchPlan): OrderRow[] {
  const byId = new Map(project.objects.map((o) => [o.id, o]));
  const rows: OrderRow[] = [];
  let color = 0;
  let last: string | null = null;
  for (const st of plan.objectStats) {
    const o = byId.get(st.id);
    if (!o || st.stitches === 0) continue;
    if (o.thread !== last) {
      color++;
      last = o.thread;
    }
    const t = project.threads.find((x) => x.id === o.thread);
    rows.push({
      n: rows.length + 1,
      color,
      name: o.name,
      type: TYPE_NAMES[o.type] ?? o.type,
      thread: t?.name ?? 'Thread',
      hex: t?.hex ?? '#000000',
      stitches: st.stitches,
    });
  }
  return rows;
}

const PAGES = { a4: { w: 210, h: 297 }, letter: { w: 215.9, h: 279.4 } } as const;
const MARGIN = 15;

/** The page a template needs: A4 or Letter (either way round), or a larger custom page. */
export function templatePage(wMm: number, hMm: number, paper: keyof typeof PAGES = 'a4'): { w: number; h: number; custom: boolean } {
  const p = PAGES[paper];
  // Room for the center marks, the title and the scale bar around the design.
  const needW = wMm + 2 * MARGIN + 10;
  const needH = hMm + 2 * MARGIN + 30;
  if (needW <= p.w && needH <= p.h) return { w: p.w, h: p.h, custom: false };
  if (needW <= p.h && needH <= p.w) return { w: p.h, h: p.w, custom: false };
  return { w: Math.ceil(Math.max(needW, p.w)), h: Math.ceil(Math.max(needH, p.h)), custom: true };
}

/**
 * Life-size template: the stitched design at 1:1 on its own page, with crosshairs through
 * its center (to line up with the hoop's template or the garment) and a 50 mm check bar.
 */
export async function templatePdf(project: Project, plan: StitchPlan, picture: { url: string; wMm: number; hMm: number } | null): Promise<Uint8Array> {
  const { jsPDF } = await import('jspdf');
  const b = plan.bounds;
  const w = b ? (b.maxX - b.minX) / 10 : 0;
  const h = b ? (b.maxY - b.minY) / 10 : 0;
  const page = templatePage(w, h);
  const doc = new jsPDF({ unit: 'mm', format: [page.w, page.h], orientation: page.w > page.h ? 'landscape' : 'portrait' });
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.text(`${project.name} · life-size template`, MARGIN, MARGIN);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(9);
  doc.setTextColor(100);
  doc.text(`${fmtLen(w * 10, 'mm')} × ${fmtLen(h * 10, 'mm')} mm · print at 100% (actual size), not "fit to page"`, MARGIN, MARGIN + 5);
  // The design, centered in the space under the title.
  const cx = page.w / 2;
  const cy = MARGIN + 12 + (page.h - MARGIN * 2 - 22) / 2;
  if (picture && b) {
    // The picture has 1 mm of padding round the stitch bounds.
    try {
      doc.addImage(picture.url, 'PNG', cx - picture.wMm / 2, cy - picture.hMm / 2, picture.wMm, picture.hMm);
    } catch {
      /* picture is optional; the marks still print */
    }
  }
  // Center crosshairs, reaching past the design so they show on the fabric.
  doc.setDrawColor(200, 40, 40);
  doc.setLineWidth(0.25);
  const reachX = w / 2 + 8;
  const reachY = h / 2 + 8;
  doc.line(cx - reachX, cy, cx + reachX, cy);
  doc.line(cx, cy - reachY, cx, cy + reachY);
  doc.circle(cx, cy, 1.5);
  // Outline of the design's size, dashed.
  doc.setDrawColor(150);
  doc.setLineDashPattern([1.5, 1.5], 0);
  doc.rect(cx - w / 2, cy - h / 2, w, h);
  doc.setLineDashPattern([], 0);
  // 50 mm check bar.
  const by = page.h - MARGIN;
  doc.setDrawColor(20);
  doc.setLineWidth(0.4);
  doc.line(MARGIN, by, MARGIN + 50, by);
  doc.line(MARGIN, by - 2, MARGIN, by + 2);
  doc.line(MARGIN + 50, by - 2, MARGIN + 50, by + 2);
  doc.setTextColor(60);
  doc.text('This bar should measure 50 mm. If not, print again at 100%.', MARGIN + 54, by + 1);
  return new Uint8Array(doc.output('arraybuffer'));
}

/** Short summary for the sewing-order table (used by the worksheet). */
export function orderLine(r: OrderRow): [string, string, string, string, string] {
  return [String(r.n), String(r.color), r.name, r.type, `${fmtInt(r.stitches)}`];
}
