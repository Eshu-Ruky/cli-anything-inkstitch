import { useEffect, useRef, useState } from 'react';
import { Icon } from '../components/Icon';
import { Dialog, NumberInput, Spinner } from '../components/ui';
import { engineStitchFile, startEngineJob, waitForEngine } from '../site';

/**
 * Uploaded artwork goes through our Ink/Stitch engine first (Ruky, 2026-12-21),
 * then its stitches open in the editor. Free: only saving a machine file is paid.
 * The customer picks the size; the in-browser tracer stays as the other choice.
 */

const MAX_MM = 305; // 12 in, the order form's largest size
const MIN_MM = 10;

/** Where the drawing is in a picture, leaving out white or see-through margins (fractions 0..1). */
function contentBox(img: HTMLImageElement): { x: number; y: number; w: number; h: number } | null {
  const scale = Math.min(1, 400 / Math.max(img.naturalWidth, img.naturalHeight));
  const w = Math.max(1, Math.round(img.naturalWidth * scale));
  const h = Math.max(1, Math.round(img.naturalHeight * scale));
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  if (!ctx) return null;
  ctx.drawImage(img, 0, 0, w, h);
  const d = ctx.getImageData(0, 0, w, h).data;
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      if (d[i + 3] < 32 || Math.min(d[i], d[i + 1], d[i + 2]) > 235) continue;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
  }
  if (x1 < x0 || y1 < y0) return null;
  return { x: x0 / w, y: y0 / h, w: (x1 - x0 + 1) / w, h: (y1 - y0 + 1) / h };
}

/**
 * The picture cut to its drawing, with a thin white edge. The engine scales the
 * whole picture to the size asked for, so white margins would make the design
 * sew smaller than the width the customer typed.
 */
async function cropToContent(file: File, img: HTMLImageElement): Promise<File> {
  const box = contentBox(img);
  if (!box || (box.w > 0.97 && box.h > 0.97)) return file;
  const W = img.naturalWidth, H = img.naturalHeight;
  const pad = Math.round(0.02 * Math.max(box.w * W, box.h * H));
  const sx = Math.max(0, Math.floor(box.x * W) - pad), sy = Math.max(0, Math.floor(box.y * H) - pad);
  const sw = Math.min(W - sx, Math.ceil(box.w * W) + 2 * pad), sh = Math.min(H - sy, Math.ceil(box.h * H) + 2 * pad);
  const c = document.createElement('canvas');
  c.width = sw;
  c.height = sh;
  const ctx = c.getContext('2d');
  if (!ctx) return file;
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, sw, sh);
  ctx.drawImage(img, sx, sy, sw, sh, 0, 0, sw, sh);
  const blob = await new Promise<Blob | null>((r) => c.toBlob(r, 'image/png'));
  return blob ? new File([blob], file.name.replace(/\.[^.]+$/, '') + '.png', { type: 'image/png' }) : file;
}

type State = { step: 'size' } | { step: 'working'; seconds: number } | { step: 'error'; message: string };

export function EngineImportDialog({
  file,
  onClose,
  onDone,
  onOpenHere,
}: {
  file: File;
  onClose(): void;
  /** The engine's stitch file, ready to open, and its true thread colours in sewing order. */
  onDone(stitches: File, colors: string[]): void;
  /** Open the picture with the studio's own tools instead (tracer or SVG shapes). */
  onOpenHere(): void;
}) {
  const [url] = useState(() => URL.createObjectURL(file));
  const [ratio, setRatio] = useState(1); // height / width of the drawing
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [width, setWidth] = useState(100);
  const [state, setState] = useState<State>({ step: 'size' });
  const signal = useRef({ cancelled: false });
  const isSvg = /\.svg$/i.test(file.name) || file.type === 'image/svg+xml';

  useEffect(() => () => URL.revokeObjectURL(url), [url]);
  useEffect(() => () => void (signal.current.cancelled = true), []);
  useEffect(() => {
    const img = new Image();
    img.onload = () => {
      if (!img.naturalWidth) return;
      imgRef.current = img;
      const box = isSvg ? null : contentBox(img);
      setRatio(box ? (box.h * img.naturalHeight) / (box.w * img.naturalWidth) : img.naturalHeight / img.naturalWidth);
    };
    img.src = url;
  }, [url, isSvg]);

  // Keep both sides inside the largest size.
  const maxWidth = Math.min(MAX_MM, MAX_MM / Math.max(ratio, 1e-6));
  const w = Math.min(width, maxWidth);
  const h = w * ratio;
  const base = file.name.replace(/\.[^.]+$/, '') || 'design';

  const run = async () => {
    signal.current = { cancelled: false };
    setState({ step: 'working', seconds: 0 });
    try {
      const art = !isSvg && imgRef.current ? await cropToContent(file, imgRef.current) : file;
      const id = await startEngineJob(art, w, h);
      const job = await waitForEngine(id, (seconds) => setState({ step: 'working', seconds }), signal.current);
      // PES keeps only the nearest colour of the Brother chart; the engine's own record has the real ones.
      const colors = (job.stitch_metadata?.color_stops ?? []).map((c) => c.color ?? '').filter((c) => /^#?[0-9a-f]{6}$/i.test(c));
      onDone(await engineStitchFile(id, base), colors);
    } catch (e) {
      if (signal.current.cancelled) return;
      setState({ step: 'error', message: e instanceof Error ? e.message : String(e) });
    }
  };

  const working = state.step === 'working';
  return (
    <Dialog
      title="Digitize your artwork"
      onClose={() => {
        signal.current.cancelled = true;
        onClose();
      }}
      maxWidth={640}
      footer={
        <>
          <button className="btn page" onClick={onOpenHere} disabled={working}>
            {isSvg ? 'Open the shapes as they are' : 'Trace it myself instead'}
          </button>
          <div className="spacer" />
          <button className="btn page pri" onClick={run} disabled={working} data-autofocus>
            <Icon name="sparkle" small />
            {state.step === 'error' ? 'Try again' : 'Digitize with our engine'}
          </button>
        </>
      }
    >
      <div className="engine-import">
        <div className="engine-art">
          <img src={url} alt={`Your artwork, ${file.name}`} />
        </div>
        <div className="engine-side">
          <p>
            Our digitizing engine turns your picture into real stitches: it picks fills, satin borders, angles and the sewing order. Then it opens here so you
            can change anything.
          </p>
          <p className="engine-free">Free to upload and edit. Your first machine file is free too.</p>
          <div className="engine-size">
            <label htmlFor="engine-width" className="prop-label">
              Width
            </label>
            <NumberInput id="engine-width" label="Width" value={w} onChange={setWidth} unit="mm" decimals={0} min={MIN_MM} max={maxWidth} />
            <span className="meta">
              × {h.toFixed(0)} mm ({(w / 25.4).toFixed(1)} × {(h / 25.4).toFixed(1)} in)
            </span>
          </div>
          {state.step === 'working' && (
            <div className="engine-status" role="status" aria-live="polite">
              <Spinner size={16} />
              <span>
                Our engine is digitizing your design… {state.seconds > 0 ? `${state.seconds} s. ` : ''}This usually takes 1 to 3 minutes.
              </span>
            </div>
          )}
          {state.step === 'error' && (
            <div className="engine-status bad" role="alert">
              <Icon name="error" small />
              <span>{state.message}</span>
            </div>
          )}
        </div>
      </div>
    </Dialog>
  );
}
