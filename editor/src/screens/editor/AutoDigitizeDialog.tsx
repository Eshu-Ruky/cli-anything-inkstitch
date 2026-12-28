import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { Dialog, ParamRow, SegmentedControl, Spinner, Switch, toast } from '../../components/ui';
import { hasTransparency, suggestColorCount, type AutoDigitizeResult, type RasterImage, type RGB } from '../../importers/autoDigitize';
import { cropRaster, dropColor, eraseStrokeInPlace, mergeColor, pointToPixel } from '../../importers/cleanup';
import type { FlashShape } from '../../importers/photoLine';
import { imageToRaster, pickFile, readAsDataUrl } from '../../importers/files';
import { MAX_SFUMATO_THREADS } from '../../importers/sfumato';
import { TraceClient } from '../../importers/traceClient';
import { rgbToHex } from '../../model/project';
import { wishFor } from '../../host';
import { getFabric } from '../../presets';
import { useEditor } from '../../store/editor';
import { backdropFromImage } from '../actions';

type Mode = 'colors' | 'threshold' | 'cross' | 'photo';
type PhotoStyle = 'color' | 'mono' | 'flash' | 'line' | 'sfumato';

/** Trace an image into stitch objects: color reduction or a black-and-white threshold. */
export function AutoDigitizeDialog({ onClose }: { onClose(): void }) {
  const project = useEditor((s) => s.project)!;
  const traceSource = useEditor((s) => s.traceSource);
  const [source, setSource] = useState<string | null>(traceSource ?? project.backdrop?.dataUrl ?? null);
  const [keepBackdrop, setKeepBackdrop] = useState(false);
  const [raster, setRaster] = useState<RasterImage | null>(null);
  /** Clean-up steps: earlier pictures, for undo. */
  const [history, setHistory] = useState<RasterImage[]>([]);
  const [editing, setEditing] = useState(false);
  const [editTool, setEditTool] = useState<'crop' | 'erase'>('crop');
  const [brush, setBrush] = useState(12);
  const [cropBox, setCropBox] = useState<[number, number, number, number] | null>(null);
  const stroke = useRef<{ img: RasterImage; pts: [number, number][] } | null>(null);
  const [mode, setMode] = useState<Mode>('colors');
  const [colors, setColors] = useState(4);
  const [removeBg, setRemoveBg] = useState(true);
  const [fillUnder, setFillUnder] = useState(true);
  const [threshold, setThreshold] = useState<number | null>(null);
  const [invert, setInvert] = useState(false);
  const [lineColor, setLineColor] = useState('#1A1A1A');
  const [sizeMm, setSizeMm] = useState(Math.round((Math.min(project.hoop.width, project.hoop.height) * 0.6) / 10));
  const [speck, setSpeck] = useState(2);
  const [cellMm, setCellMm] = useState(2.5);
  const [photoStyle, setPhotoStyle] = useState<PhotoStyle>('color');
  const [flashShape, setFlashShape] = useState<FlashShape>('oval');
  const [flashFrame, setFlashFrame] = useState(true);
  const [frameColor, setFrameColor] = useState('#B8862F');
  const [brightness, setBrightness] = useState(0);
  const [contrast, setContrast] = useState(0);
  const [rowMm, setRowMm] = useState(1.2);
  const [density, setDensity] = useState(100);
  /** Sfumato: off at first, as skin is often the colour of the wall behind it. */
  const [bareBg, setBareBg] = useState(false);
  const [fabricColor, setFabricColor] = useState(() => getFabric(project.fabricPreset).color);
  const [show, setShow] = useState<'trace' | 'original'>('trace');
  const [outlines, setOutlines] = useState(true);
  const [result, setResult] = useState<AutoDigitizeResult | null>(null);
  /** The photo style the current result was made with (results arrive after a short wait). */
  const [resultStyle, setResultStyle] = useState<PhotoStyle>('color');
  const [busy, setBusy] = useState(false);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const client = useMemo(() => new TraceClient(), []);
  useEffect(() => () => client.dispose(), [client]);

  useEffect(() => {
    if (!source) return;
    let alive = true;
    setBusy(true);
    imageToRaster(source, 1600)
      .then((r) => {
        if (!alive) return;
        setRaster(r);
        setHistory([]);
        // Start with as many colors as the picture really has (a flat logo gets all of its own).
        setColors(suggestColorCount(r));
        // A page that opened the picture here says how wide it is on the product.
        const width = wishFor(project.id)?.widthMm;
        if (width) {
          const k = Math.min(width / r.width, (project.hoop.width / 10) * 0.95 / r.width, (project.hoop.height / 10) * 0.95 / r.height);
          setSizeMm(Math.max(10, Math.round(k * Math.max(r.width, r.height))));
        }
      })
      .catch(() => {
        toast('Could not read that image.', 'error');
        setBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [source, project.id, project.hoop.width, project.hoop.height]);

  // Clean-up made parts transparent: the background colour is still left out as for any picture.
  const cleanedUp = useMemo(() => history.length > 0 && !hasTransparency(history[0]), [history]);

  // Re-trace (debounced, in the worker) whenever an option changes.
  useEffect(() => {
    if (!raster) return;
    setBusy(true);
    const t = window.setTimeout(() => {
      const req = client.trace(raster, {
        mode,
        colors,
        removeBackground: mode === 'photo' && photoStyle === 'sfumato' ? bareBg : removeBg,
        fillUnder,
        threshold,
        invert,
        lineColor,
        size: sizeMm * 10,
        cellSize: Math.round(cellMm * 10),
        cleanedUp,
        photoStyle,
        flashShape,
        flashFrame,
        frameColor,
        brightness,
        contrast,
        rowGap: Math.round(rowMm * 10),
        threadDensity: density / 100,
        fabricColor,
        minAreaMm2: speck,
        threads: project.threads,
      });
      const mine = client.latest;
      req
        .then((r) => {
          if (mine !== client.latest) return;
          setResult(r);
          setResultStyle(photoStyle);
          setBusy(false);
        })
        .catch(() => {
          if (mine === client.latest) setBusy(false);
        });
    }, 180);
    return () => window.clearTimeout(t);
  }, [raster, mode, colors, removeBg, fillUnder, threshold, invert, lineColor, sizeMm, speck, cellMm, cleanedUp, photoStyle, flashShape, flashFrame, frameColor, brightness, contrast, rowMm, density, bareBg, fabricColor, project.threads, client]);

  // Draw the trace preview (or the original) at full trace resolution.
  useEffect(() => {
    const c = canvasRef.current;
    if (!c || !raster) return;
    const img = editing || show === 'original' || !result ? raster : result.preview;
    c.width = img.width;
    c.height = img.height;
    const ctx = c.getContext('2d');
    if (!ctx) return;
    ctx.putImageData(new ImageData(new Uint8ClampedArray(img.data), img.width, img.height), 0, 0);
  }, [raster, result, show, editing]);

  const outlinePath = useMemo(
    () => (result?.outlines ?? []).map((r) => `M${r.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join('L')}Z`).join(''),
    [result],
  );

  const pushEdit = (next: RasterImage) => {
    if (!raster || next === raster) return;
    setHistory((h) => [...h, raster]);
    setRaster(next);
  };
  const undoEdit = () => {
    const prev = history[history.length - 1];
    if (!prev) return;
    setHistory((h) => h.slice(0, -1));
    setRaster(prev);
  };
  const resetEdits = () => {
    if (!history.length) return;
    setRaster(history[0]);
    setHistory([]);
  };
  /** Merge one found colour into another, or leave it out; the tracer then looks for one colour fewer. */
  const recolor = (from: number, to: number | null) => {
    if (!raster || !result) return;
    pushEdit(to === null ? dropColor(raster, result.palette, from) : mergeColor(raster, result.palette, from, to));
    setColors((c) => Math.max(2, c - 1));
  };
  const toPixel = (e: React.PointerEvent): [number, number] | null => {
    const c = canvasRef.current;
    if (!c || !raster) return null;
    return pointToPixel(e.clientX, e.clientY, c.getBoundingClientRect(), raster);
  };
  const redraw = (img: RasterImage) => {
    const ctx = canvasRef.current?.getContext('2d');
    if (ctx) ctx.putImageData(new ImageData(new Uint8ClampedArray(img.data), img.width, img.height), 0, 0);
  };
  const onEditDown = (e: React.PointerEvent) => {
    const p = toPixel(e);
    if (!p || !raster) return;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    if (editTool === 'crop') setCropBox([p[0], p[1], p[0], p[1]]);
    else {
      const img = { width: raster.width, height: raster.height, data: new Uint8ClampedArray(raster.data) };
      stroke.current = { img, pts: [p] };
      eraseStrokeInPlace(img, [p], brushPx());
      redraw(img);
    }
  };
  const onEditMove = (e: React.PointerEvent) => {
    const p = toPixel(e);
    if (!p) return;
    if (editTool === 'crop') setCropBox((b) => (b ? [b[0], b[1], p[0], p[1]] : b));
    else if (stroke.current) {
      const st = stroke.current;
      eraseStrokeInPlace(st.img, [st.pts[st.pts.length - 1], p], brushPx());
      st.pts.push(p);
      redraw(st.img);
    }
  };
  const onEditUp = () => {
    if (editTool === 'crop' && cropBox && raster) {
      pushEdit(cropRaster(raster, ...cropBox));
      setCropBox(null);
    } else if (stroke.current) {
      pushEdit(stroke.current.img);
      stroke.current = null;
    }
  };
  /** Brush radius in picture pixels: the slider is in screen pixels. */
  const brushPx = () => {
    const c = canvasRef.current;
    if (!c || !raster) return brush;
    const r = c.getBoundingClientRect();
    return brush / Math.min(r.width / raster.width, r.height / raster.height);
  };

  const choose = async () => {
    const f = await pickFile('.png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp');
    if (f) {
      setResult(null);
      setSource(await readAsDataUrl(f));
    }
  };

  const add = async () => {
    if (!result || !result.objects.length) return;
    const s = useEditor.getState();
    s.addObjects(result.objects, result.threads);
    if (keepBackdrop && source) s.setBackdrop(await backdropFromImage(source, project.hoop));
    s.setView('artwork');
    toast(`Added ${result.objects.length} objects. Review them in the Sequence list.`);
    onClose();
  };

  /** Place the image as a tracing backdrop instead of converting it. */
  const useAsBackdrop = async () => {
    if (!source) return;
    const s = useEditor.getState();
    s.setBackdrop(await backdropFromImage(source, project.hoop));
    s.setView('artwork');
    s.select([]);
    toast('Image added as a backdrop. Its settings are in the Backdrop section on the right.');
    onClose();
  };

  const fills = result?.objects.filter((o) => o.type === 'tatami').length ?? 0;
  const satins = result?.objects.filter((o) => o.type === 'satin').length ?? 0;

  return (
    <Dialog
      title="Trace image"
      onClose={onClose}
      maxWidth={980}
      footer={
        <>
          <div className="spacer" />
          <button className="btn page" onClick={onClose}>
            Cancel
          </button>
          <button className="btn page" disabled={!source} onClick={() => void useAsBackdrop()}>
            Use as backdrop
          </button>
          <button className="btn page pri" disabled={busy || !result?.objects.length} onClick={() => void add()}>
            Add {result?.objects.length ?? 0} objects
          </button>
        </>
      }
    >
      <div className="ad-body">
        {!source ? (
          <div className="ad-empty">
            <Icon name="image" />
            <p>Choose a PNG or JPG — a logo or drawing with clear shapes works best.</p>
            <button className="btn pri page" onClick={choose} data-autofocus>
              Choose image…
            </button>
          </div>
        ) : (
          <>
            <div className="ad-preview">
              <div className="ad-stage">
                <canvas ref={canvasRef} aria-label={show === 'original' ? 'Original image' : 'Trace preview'} role="img" />
                {outlines && show === 'trace' && !editing && raster && (
                  <svg className="ad-outlines" viewBox={`0 0 ${raster.width} ${raster.height}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
                    <path d={outlinePath} fill="none" stroke="var(--sb-handle)" strokeWidth={1.2} vectorEffect="non-scaling-stroke" />
                  </svg>
                )}
                {editing && raster && (
                  <div
                    className={`ad-edit-layer ${editTool}`}
                    role="application"
                    aria-label={editTool === 'crop' ? 'Drag to crop the picture' : 'Drag to erase'}
                    onPointerDown={onEditDown}
                    onPointerMove={onEditMove}
                    onPointerUp={onEditUp}
                  >
                    {cropBox && (
                      <svg viewBox={`0 0 ${raster.width} ${raster.height}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
                        <rect
                          x={Math.min(cropBox[0], cropBox[2])}
                          y={Math.min(cropBox[1], cropBox[3])}
                          width={Math.abs(cropBox[2] - cropBox[0])}
                          height={Math.abs(cropBox[3] - cropBox[1])}
                          fill="rgba(255,255,255,.08)"
                          stroke="var(--sb-handle)"
                          strokeWidth={1.5}
                          strokeDasharray="6 4"
                          vectorEffect="non-scaling-stroke"
                        />
                      </svg>
                    )}
                  </div>
                )}
                {busy && !editing && (
                  <div className="ad-busy" role="status">
                    <Spinner size={14} /> Tracing…
                  </div>
                )}
              </div>
              {editing ? (
                <div className="ad-preview-bar ad-tools">
                  <SegmentedControl<'crop' | 'erase'>
                    label="Clean-up tool"
                    value={editTool}
                    onChange={setEditTool}
                    options={[
                      { value: 'crop', label: 'Crop' },
                      { value: 'erase', label: 'Eraser' },
                    ]}
                  />
                  {editTool === 'erase' && (
                    <label className="check">
                      Size
                      <input type="range" aria-label="Eraser size" min={4} max={40} value={brush} onChange={(e) => setBrush(Number(e.target.value))} />
                    </label>
                  )}
                  <div className="spacer" />
                  <button className="btn small" disabled={!history.length} onClick={undoEdit}>
                    Undo
                  </button>
                  <button className="btn small" disabled={!history.length} onClick={resetEdits}>
                    Start over
                  </button>
                  <button className="btn small pri" onClick={() => setEditing(false)}>
                    Done
                  </button>
                </div>
              ) : (
              <div className="ad-preview-bar">
                <SegmentedControl<'trace' | 'original'>
                  label="Preview"
                  value={show}
                  onChange={setShow}
                  options={[
                    { value: 'trace', label: 'Trace' },
                    { value: 'original', label: 'Original' },
                  ]}
                />
                <label className="check">
                  <input type="checkbox" checked={outlines} onChange={(e) => setOutlines(e.target.checked)} />
                  Outlines
                </label>
                <div className="spacer" />
                <button className="btn small" onClick={() => setEditing(true)}>
                  Clean up picture
                </button>
                <button className="btn small" onClick={choose}>
                  Another image…
                </button>
              </div>
              )}
            </div>
            <div className="ad-controls">
              <SegmentedControl<Mode>
                label="Trace mode"
                grid
                tall
                value={mode}
                onChange={setMode}
                options={[
                  { value: 'colors', label: 'Colors' },
                  { value: 'threshold', label: 'Threshold' },
                  { value: 'cross', label: 'Cross stitch' },
                  { value: 'photo', label: 'Photo' },
                ]}
              />
              {mode === 'photo' && (
                <>
                  <SegmentedControl<PhotoStyle>
                    label="Photo style"
                    grid
                    value={photoStyle}
                    onChange={(v) => {
                      setPhotoStyle(v);
                      // One line needs closer spacing to show a face.
                      if (v === 'line' && rowMm > 1) setRowMm(0.8);
                      // Few threads, laid over each other, make the in-between tones.
                      if (v === 'sfumato') setColors(6);
                    }}
                    options={[
                      { value: 'color', label: 'Color' },
                      { value: 'mono', label: 'Mono' },
                      { value: 'flash', label: 'Flash' },
                      { value: 'line', label: 'One line' },
                      { value: 'sfumato', label: 'Sfumato' },
                    ]}
                  />
                  <p className="note">
                    {photoStyle === 'color'
                      ? 'Layers of thread colors mix like a print.'
                      : photoStyle === 'mono'
                      ? 'One thread, shaded by how dark the photo is.'
                      : photoStyle === 'flash'
                      ? 'Quick one-thread photo in a shape, with a satin frame in a second color.'
                      : photoStyle === 'line'
                      ? 'One running line that never crosses itself, closer together where the photo is dark.'
                      : 'Threads that wander and cross, so the shades melt into each other. Best 80 mm or larger.'}
                  </p>
                  <div className="prop-grid">
                    {photoStyle === 'sfumato' ? (
                      <ParamRow label="Thread" value={density} min={50} max={150} step={5} unit="%" decimals={0} numLabel="Amount of thread in percent" onChange={(v) => setDensity(Math.round(v))} />
                    ) : (
                      <ParamRow
                        label={photoStyle === 'line' ? 'Spacing' : 'Rows'}
                        value={rowMm}
                        min={0.6}
                        max={3}
                        step={0.1}
                        unit="mm"
                        decimals={1}
                        numLabel={photoStyle === 'line' ? 'Line spacing in millimetres' : 'Row spacing in millimetres'}
                        onChange={setRowMm}
                      />
                    )}
                    {(photoStyle === 'color' || photoStyle === 'sfumato') && <ParamRow label="Colors" value={colors} min={2} max={photoStyle === 'sfumato' ? MAX_SFUMATO_THREADS : 12} step={1} unit="" decimals={0} numLabel="Number of colors" onChange={(v) => setColors(Math.round(v))} />}
                    <ParamRow label="Brightness" value={brightness} min={-50} max={50} step={1} unit="" decimals={0} numLabel="Brightness" onChange={(v) => setBrightness(Math.round(v))} />
                    <ParamRow label="Contrast" value={contrast} min={-50} max={50} step={1} unit="" decimals={0} numLabel="Contrast" onChange={(v) => setContrast(Math.round(v))} />
                  </div>
                  {photoStyle === 'flash' && (
                    <>
                      <SegmentedControl<FlashShape>
                        label="Flash shape"
                        grid
                        value={flashShape}
                        onChange={setFlashShape}
                        options={[
                          { value: 'rect', label: 'Rectangle' },
                          { value: 'oval', label: 'Oval' },
                          { value: 'circle', label: 'Circle' },
                        ]}
                      />
                      <div className="ad-frame-row">
                        <label htmlFor="flash-frame">Frame</label>
                        <Switch id="flash-frame" checked={flashFrame} onChange={setFlashFrame} label="Frame" />
                        {flashFrame && (
                          <label className="check">
                            Frame color
                            <input type="color" aria-label="Frame color" value={frameColor.toLowerCase()} onChange={(e) => setFrameColor(e.target.value)} />
                          </label>
                        )}
                      </div>
                    </>
                  )}
                  {photoStyle === 'sfumato' ? (
                    <>
                      <label className="check">
                        Fabric color
                        <input type="color" aria-label="Fabric color" value={fabricColor.toLowerCase()} onChange={(e) => setFabricColor(e.target.value)} />
                      </label>
                      {result && !result.transparent && (
                        <label className="check">
                          <input type="checkbox" checked={bareBg} onChange={(e) => setBareBg(e.target.checked)} />
                          Leave the background color unstitched
                        </label>
                      )}
                    </>
                  ) : photoStyle !== 'color' ? (
                    <label className="check">
                      Thread
                      <input type="color" aria-label="Thread color" value={lineColor.toLowerCase()} onChange={(e) => setLineColor(e.target.value)} />
                    </label>
                  ) : (
                    result && (
                      <PaletteChips palette={result.palette} background={result.background} onRecolor={recolor} />
                    )
                  )}
                </>
              )}
              {mode === 'photo' ? null : mode !== 'threshold' ? (
                <>
                  <div className="prop-grid">
                    <ParamRow label="Colors" value={colors} min={2} max={12} step={1} unit="" decimals={0} numLabel="Number of colors" onChange={(v) => setColors(Math.round(v))} />
                  </div>
                  {result && (
                    <PaletteChips palette={result.palette} background={result.background} onRecolor={recolor} />
                  )}
                  {result?.transparent ? (
                    <p className="note">Transparent areas are not stitched.</p>
                  ) : (
                    <label className="check">
                      <input type="checkbox" checked={removeBg} onChange={(e) => setRemoveBg(e.target.checked)} />
                      Leave the background color unstitched
                    </label>
                  )}
                  {mode === 'colors' ? (
                    <label className="check">
                      <input type="checkbox" checked={fillUnder} onChange={(e) => setFillUnder(e.target.checked)} />
                      Fill under details (no gaps between colors)
                    </label>
                  ) : (
                    <div className="prop-grid">
                      <ParamRow label="Cell" value={cellMm} min={1} max={8} step={0.5} unit="mm" decimals={1} numLabel="Cross size in millimetres" onChange={setCellMm} />
                    </div>
                  )}
                </>
              ) : (
                <>
                  <div className="prop-grid">
                    <ParamRow
                      label="Threshold"
                      value={threshold ?? result?.threshold ?? 128}
                      min={1}
                      max={254}
                      step={1}
                      unit=""
                      decimals={0}
                      numLabel="Threshold gray level"
                      onChange={(v) => setThreshold(Math.round(v))}
                    />
                  </div>
                  <div className="prop-line">
                    <button className="btn small" aria-pressed={threshold === null} onClick={() => setThreshold(null)}>
                      {threshold === null ? 'Auto contrast ✓' : 'Auto contrast'}
                    </button>
                    <label className="check">
                      <input type="checkbox" checked={invert} onChange={(e) => setInvert(e.target.checked)} />
                      Invert
                    </label>
                    <label className="check">
                      Thread
                      <input type="color" aria-label="Thread color" value={lineColor.toLowerCase()} onChange={(e) => setLineColor(e.target.value)} />
                    </label>
                  </div>
                </>
              )}
              <div className="prop-grid">
                <ParamRow
                  label="Size"
                  value={sizeMm}
                  min={10}
                  max={Math.round(Math.max(project.hoop.width, project.hoop.height) / 10)}
                  step={1}
                  unit="mm"
                  decimals={0}
                  numLabel="Longest side in millimetres"
                  onChange={(v) => setSizeMm(Math.round(v))}
                />
                {mode !== 'cross' && mode !== 'photo' && <ParamRow label="Drop specks" value={speck} min={0.5} max={20} step={0.5} unit="mm²" decimals={1} numLabel="Drop areas smaller than square millimetres" onChange={setSpeck} />}
              </div>
              <label className="check">
                <input type="checkbox" checked={keepBackdrop} onChange={(e) => setKeepBackdrop(e.target.checked)} />
                Keep the image as a backdrop
              </label>
              {result && (
                <p className="note">
                  {mode === 'cross'
                    ? `${result.objects.length} colors of cross stitch.`
                    : mode === 'photo'
                    ? resultStyle === 'line'
                      ? `One line, ${stitchTotal(result).toLocaleString()} stitches.`
                      : resultStyle === 'sfumato'
                      ? `${result.objects.length} threads, ${stitchTotal(result).toLocaleString()} stitches.${result.full ? ' That is the most allowed, so parts of the photo are missing. Make it smaller or use less thread.' : ''}`
                      : `${result.objects.length} photo layers.`
                    : `${result.objects.length} objects: ${fills} fills, ${satins} satin.${result.dropped ? ` ${result.dropped} specks dropped.` : ''}`}
                </p>
              )}
            </div>
          </>
        )}
      </div>
    </Dialog>
  );
}

const stitchTotal = (r: AutoDigitizeResult) => r.objects.reduce((n, o) => n + (o.geometry.kind === 'stitches' ? Math.round(o.geometry.data.length / 3) : 0), 0);

/**
 * The colours the tracer found. Click one to merge it into another colour or to leave it out
 * (it is then not sewn).
 */
function PaletteChips({ palette, background, onRecolor }: { palette: RGB[]; background: number | null; onRecolor(from: number, to: number | null): void }) {
  const [picked, setPicked] = useState<number | null>(null);
  const hex = (i: number) => rgbToHex(...palette[i]);
  return (
    <div className="ad-colors">
      <div className="ad-palette" role="group" aria-label="Colors found">
        {palette.map((c, i) => (
          <button
            key={i}
            type="button"
            className={`swatch-dot lg${i === background ? ' removed' : ''}${i === picked ? ' picked' : ''}`}
            style={{ background: rgbToHex(...c) }}
            title={i === background ? `${hex(i)} · background (not stitched)` : hex(i)}
            aria-label={`Color ${i + 1}: ${hex(i)}${i === background ? ', background' : ''}`}
            aria-pressed={i === picked}
            onClick={() => setPicked(i === picked ? null : i)}
          />
        ))}
      </div>
      {picked === null ? (
        palette.length > 2 && <p className="note">Click a color to merge it into another or leave it out.</p>
      ) : (
        <div className="ad-merge" role="group" aria-label="Merge color">
          <span>Merge into</span>
          {palette.map((c, i) =>
            i === picked ? null : (
              <button
                key={i}
                type="button"
                className="swatch-dot"
                style={{ background: rgbToHex(...c) }}
                aria-label={`Merge into ${hex(i)}`}
                title={hex(i)}
                onClick={() => {
                  onRecolor(picked, i);
                  setPicked(null);
                }}
              />
            ),
          )}
          <button
            type="button"
            className="btn small"
            onClick={() => {
              onRecolor(picked, null);
              setPicked(null);
            }}
          >
            Leave it out
          </button>
        </div>
      )}
    </div>
  );
}
