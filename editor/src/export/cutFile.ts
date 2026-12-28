import { areasOf, type Area, type P } from '../engine/geom';
import type { StitchObject } from '../model/types';

/** The appliqué fabric pieces, each keeping its holes. */
export function appliquePieces(objs: StitchObject[]): Area[] {
  return objs.filter((o) => o.type === 'applique').flatMap((o) => areasOf(o.geometry));
}

function boundsOf(areas: Area[]) {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const a of areas)
    for (const [x, y] of a.outer) {
      minX = Math.min(minX, x);
      minY = Math.min(minY, y);
      maxX = Math.max(maxX, x);
      maxY = Math.max(maxY, y);
    }
  return { minX, minY, maxX, maxY };
}

/** 2 mm margin round the pieces (0.1 mm). */
const M = 20;

/** Every ring of the pieces in mm from the top-left of the sheet, y down; `mirror` flips left-right. */
function sheetRings(areas: Area[], mirror = false): { rings: P[][]; w: number; h: number } {
  const b = boundsOf(areas);
  const w = (b.maxX - b.minX + 2 * M) / 10;
  const h = (b.maxY - b.minY + 2 * M) / 10;
  const rings = areas.flatMap((a) => [a.outer, ...a.holes]).map((r) =>
    r.map(([x, y]) => {
      const mx = (x - b.minX + M) / 10;
      return [mirror ? w - mx : mx, (y - b.minY + M) / 10] as P;
    }),
  );
  return { rings, w, h };
}

/**
 * The appliqué fabric pieces as an SVG at true size (mm), for a cutting machine or to print
 * as a template. Each piece keeps its holes.
 */
export function appliqueCutSvg(objs: StitchObject[], mirror = false): string | null {
  const areas = appliquePieces(objs);
  if (!areas.length) return null;
  const { rings, w, h } = sheetRings(areas, mirror);
  const f = (v: number) => v.toFixed(2);
  const d = rings.map((r) => `M${r.map(([x, y]) => `${f(x)} ${f(y)}`).join('L')}Z`).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${f(w)}mm" height="${f(h)}mm" viewBox="0 0 ${f(w)} ${f(h)}"><path d="${d}" fill="none" stroke="#000" stroke-width="0.2" fill-rule="evenodd"/></svg>`;
}

/**
 * DXF (R12, closed polylines in mm): opens in Silhouette Studio, Cricut Design Space,
 * ScanNCut CanvasWorkspace and most cutting software.
 */
export function appliqueCutDxf(objs: StitchObject[]): string | null {
  const areas = appliquePieces(objs);
  if (!areas.length) return null;
  const { rings, h } = sheetRings(areas);
  const out: string[] = ['0', 'SECTION', '2', 'HEADER', '9', '$INSUNITS', '70', '4', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES'];
  for (const r of rings) {
    out.push('0', 'POLYLINE', '8', 'CUT', '66', '1', '70', '1');
    // DXF y points up.
    for (const [x, y] of r) out.push('0', 'VERTEX', '8', 'CUT', '10', x.toFixed(3), '20', (h - y).toFixed(3));
    out.push('0', 'SEQEND');
  }
  out.push('0', 'ENDSEC', '0', 'EOF');
  return out.join('\n') + '\n';
}

/** HPGL plotter file (.plt), 40 units per mm, for vinyl and fabric cutters. */
export function appliqueCutPlt(objs: StitchObject[]): string | null {
  const areas = appliquePieces(objs);
  if (!areas.length) return null;
  const { rings, h } = sheetRings(areas);
  const u = (v: number) => Math.round(v * 40);
  const cmds = ['IN', 'SP1'];
  for (const r of rings) {
    if (!r.length) continue;
    const pts = [...r, r[0]].map(([x, y]) => `${u(x)},${u(h - y)}`);
    cmds.push(`PU${pts[0]}`, `PD${pts.slice(1).join(',')}`);
  }
  cmds.push('PU0,0', 'SP0');
  return cmds.join(';') + ';\n';
}

/**
 * The fabric pieces at 1:1 on a PDF page, for tracing onto fusible web. Mirrored, because the
 * fusible is traced on the back of the fabric.
 */
export async function appliquePatternPdf(objs: StitchObject[], title: string, mirror = true): Promise<Uint8Array | null> {
  const areas = appliquePieces(objs);
  if (!areas.length) return null;
  const { rings, w, h } = sheetRings(areas, mirror);
  const { jsPDF } = await import('jspdf');
  const margin = 15;
  const pw = Math.max(210, Math.ceil(w + 2 * margin));
  const ph = Math.max(297, Math.ceil(h + 2 * margin + 25));
  const doc = new jsPDF({ unit: 'mm', format: [pw, ph], orientation: pw > ph ? 'landscape' : 'portrait' });
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.text(`${title} · appliqué pieces${mirror ? ' (mirrored)' : ''}`, margin, margin);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(9);
  doc.setTextColor(100);
  doc.text(mirror ? 'Mirrored for fusible web: trace onto the paper side, iron on the back of the fabric.' : 'Actual size: cut along the lines.', margin, margin + 5);
  doc.text('Print at 100% (actual size), not "fit to page".', margin, margin + 10);
  doc.setDrawColor(0);
  doc.setLineWidth(0.3);
  const ox = margin;
  const oy = margin + 15;
  for (const r of rings) {
    if (r.length < 2) continue;
    const segs = r.slice(1).map((p, i) => [p[0] - r[i][0], p[1] - r[i][1]]);
    segs.push([r[0][0] - r[r.length - 1][0], r[0][1] - r[r.length - 1][1]]);
    doc.lines(segs, ox + r[0][0], oy + r[0][1], [1, 1], 'S', true);
  }
  const by = ph - margin;
  doc.setLineWidth(0.4);
  doc.line(margin, by, margin + 50, by);
  doc.line(margin, by - 2, margin, by + 2);
  doc.line(margin + 50, by - 2, margin + 50, by + 2);
  doc.setTextColor(60);
  doc.text('This bar should measure 50 mm.', margin + 54, by + 1);
  return new Uint8Array(doc.output('arraybuffer'));
}
