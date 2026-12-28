import { toast } from '../../components/ui';
import { backgroundEngine } from '../../engine/client';
import { colorSheetPdf, downloadBytes, fileBaseName } from '../../export/export';
import { templatePdf } from '../../export/print';
import { designImage } from '../../render/stitchRender';
import { useEditor } from '../../store/editor';

/** The design and its current stitches, or null (with a note) when there is nothing to print. */
function current() {
  const { project, plan } = useEditor.getState();
  if (!project || !plan?.stitchCount) {
    toast('Add something to stitch first.', 'error');
    return null;
  }
  return { project, plan };
}

/** Worksheet PDF: picture, size, colors and sewing order, to keep beside the machine. */
export async function downloadWorksheet(): Promise<void> {
  const c = current();
  if (!c) return;
  try {
    const r = await backgroundEngine().run(c.project, { thumbnail: { width: 480, height: 360 } });
    downloadBytes(await colorSheetPdf(c.project, c.plan, r.thumbnail), `${fileBaseName(c.project)}-worksheet.pdf`, 'application/pdf');
  } catch (e) {
    toast(`Could not make the worksheet: ${e instanceof Error ? e.message : String(e)}`, 'error');
  }
}

/** Life-size template PDF: the design at 1:1 with center marks, to place it on the garment. */
export async function downloadTemplate(): Promise<void> {
  const c = current();
  if (!c) return;
  try {
    downloadBytes(await templatePdf(c.project, c.plan, designImage(c.project, c.plan, 12)), `${fileBaseName(c.project)}-template.pdf`, 'application/pdf');
  } catch (e) {
    toast(`Could not make the template: ${e instanceof Error ? e.message : String(e)}`, 'error');
  }
}

/** A picture of the stitched design (PNG, transparent background, up to 20 pixels per mm). */
export async function downloadPicture(): Promise<void> {
  const c = current();
  if (!c) return;
  const b = c.plan.bounds;
  const longest = b ? Math.max(b.maxX - b.minX, b.maxY - b.minY) / 10 : 100;
  // 20 px per mm, but never wider than 8000 px (browsers refuse huge canvases).
  const img = designImage(c.project, c.plan, Math.min(20, 8000 / Math.max(1, longest)));
  if (!img) return void toast('Could not draw the picture.', 'error');
  const bytes = new Uint8Array(await (await fetch(img.url)).arrayBuffer());
  downloadBytes(bytes, `${fileBaseName(c.project)}.png`, 'image/png');
}
