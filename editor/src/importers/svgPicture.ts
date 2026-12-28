/**
 * SVGs that hold a picture instead of shapes.
 *
 * Canva, online "PNG to SVG" converters and many phone apps save an SVG that is
 * only a wrapper round a PNG or JPG (an <image> element). Neither the studio's
 * shape importer nor our engine can sew that: the studio found "No shapes" and
 * the engine failed (Ruky, 2026-12-23). Such a file is handled as the picture
 * it is: drawn to a PNG, then traced like any other picture.
 */

const XLINK = 'http://www.w3.org/1999/xlink';

type Parsed = { doc: Document; root: SVGSVGElement; images: Element[] };

function parse(text: string): Parsed | null {
  const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
  const root = doc.documentElement;
  if (!root || root.nodeName.toLowerCase() !== 'svg' || doc.getElementsByTagName('parsererror').length) return null;
  return { doc, root: root as unknown as SVGSVGElement, images: Array.from(doc.getElementsByTagName('image')) };
}

function hrefOf(el: Element): string {
  return (el.getAttribute('href') || el.getAttributeNS(XLINK, 'href') || el.getAttribute('xlink:href') || '').trim();
}

/** True when the SVG holds a picture (an <image>) that must be traced, not opened as shapes. */
export function svgHasPicture(text: string): boolean {
  if (!/<image[\s>]/i.test(text)) return false;
  return (parse(text)?.images.length ?? 0) > 0;
}

/** The size the SVG is drawn at, in its own units (viewBox first, then width/height). */
function svgSize(root: Element): { w: number; h: number } | null {
  const vb = (root.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number);
  if (vb.length === 4 && vb[2] > 0 && vb[3] > 0) return { w: vb[2], h: vb[3] };
  const w = parseFloat(root.getAttribute('width') || '');
  const h = parseFloat(root.getAttribute('height') || '');
  if (w > 0 && h > 0) return { w, h };
  return null;
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Could not draw this SVG.'));
    img.src = src;
  });
}

function toPng(canvas: HTMLCanvasElement): Promise<Blob | null> {
  return new Promise((resolve) => {
    try {
      canvas.toBlob((b) => resolve(b), 'image/png');
    } catch {
      resolve(null); // a browser that marks the canvas as unsafe to read
    }
  });
}

/** Whether a canvas has anything but white or see-through pixels (checked on a small copy). */
function hasDrawing(canvas: HTMLCanvasElement): boolean {
  const s = Math.min(1, 200 / Math.max(canvas.width, canvas.height));
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(canvas.width * s));
  c.height = Math.max(1, Math.round(canvas.height * s));
  const ctx = c.getContext('2d', { willReadFrequently: true });
  if (!ctx) return true;
  ctx.drawImage(canvas, 0, 0, c.width, c.height);
  try {
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 32 && Math.min(d[i], d[i + 1], d[i + 2]) < 235) return true;
    return false;
  } catch {
    return true;
  }
}

const LONG_SIDE_PX = 2000;
const NOT_IN_FILE =
  "This SVG only links to a picture stored somewhere else, so the picture isn't inside the file. Please upload the picture itself (PNG or JPG).";

/**
 * Turn a picture-holding SVG into a PNG file with the same name, white behind it.
 * The whole SVG is drawn, so shapes next to the picture come along too. When the
 * browser won't draw it, the embedded picture itself is used.
 */
export async function svgPictureToPng(file: File): Promise<File> {
  const text = await file.text();
  const parsed = parse(text);
  if (!parsed || !parsed.images.length) throw new Error('This SVG has no picture in it.');
  const name = (file.name.replace(/\.[^.]+$/, '') || 'artwork') + '.png';
  const embedded = parsed.images.map(hrefOf).filter((h) => /^data:image\/(png|jpe?g|webp|gif)/i.test(h));
  if (!embedded.length) throw new Error(NOT_IN_FILE);

  const size = svgSize(parsed.root);
  if (size) {
    const scale = LONG_SIDE_PX / Math.max(size.w, size.h);
    const w = Math.max(1, Math.round(size.w * scale));
    const h = Math.max(1, Math.round(size.h * scale));
    // Give the SVG a pixel size so every browser draws it at full detail.
    parsed.root.setAttribute('width', String(w));
    parsed.root.setAttribute('height', String(h));
    if (!parsed.root.getAttribute('viewBox')) parsed.root.setAttribute('viewBox', `0 0 ${size.w} ${size.h}`);
    const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(parsed.doc)], { type: 'image/svg+xml' }));
    try {
      const img = await loadImage(url);
      const c = document.createElement('canvas');
      c.width = w;
      c.height = h;
      const ctx = c.getContext('2d');
      if (ctx) {
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, w, h);
        ctx.drawImage(img, 0, 0, w, h);
        if (hasDrawing(c)) {
          const blob = await toPng(c);
          if (blob) return new File([blob], name, { type: 'image/png' });
        }
      }
    } catch {
      // fall through to the embedded picture
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  // Fallback: the largest embedded picture, redrawn as a PNG (our engine takes PNG and JPG).
  const best = embedded.sort((a, b) => b.length - a.length)[0];
  const img = await loadImage(best);
  const c = document.createElement('canvas');
  c.width = img.naturalWidth || 1;
  c.height = img.naturalHeight || 1;
  const ctx = c.getContext('2d');
  if (!ctx) throw new Error('Could not draw this SVG.');
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.drawImage(img, 0, 0);
  const blob = await toPng(c);
  if (!blob) throw new Error('Could not draw this SVG.');
  return new File([blob], name, { type: 'image/png' });
}

/** For an SVG file: the PNG to trace when it holds a picture, else the file itself. */
export async function pictureIfSvgHoldsOne(file: File): Promise<File> {
  return svgHasPicture(await file.text()) ? svgPictureToPng(file) : file;
}
