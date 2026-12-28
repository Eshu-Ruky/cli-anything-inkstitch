import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { ParamRow, SegmentedControl, Select, Spinner, Switch, toast } from '../../components/ui';
import { geometryBounds } from '../../engine/geom';
import { ensureCssFont, fontDisplayName, isGoogleFont, loadCatalog, nearestWeight, type FontEntry } from '../../importers/fontCatalog';
import { fontMetrics, lineStep, loadSpecFont, textLetters, textLines } from '../../importers/lettering';
import type { LetterAdjust, StitchObject, TextSpec, TextWarp } from '../../model/types';
import type { Units } from '../../model/units';
import { useEditor } from '../../store/editor';
import { toScreen, type View } from './canvasMath';
import { FontPicker } from './FontPicker';
import { applyTextSpec } from './textOps';
import { LenRow } from './PanelRows';

interface Metrics {
  unitsPerEm: number;
  capHeight: number;
  ascender: number;
  descender: number;
}

/** CSS family + vertical metrics for a spec's font, so live text lines up with the stitches. */
function useLiveFont(spec: TextSpec) {
  const [state, setState] = useState<{ css: string; m: Metrics } | null>(null);
  useEffect(() => {
    let alive = true;
    Promise.all([ensureCssFont(spec.font, isGoogleFont(spec.font) ? spec.weight ?? 400 : undefined), loadSpecFont(spec)])
      .then(([css, font]) => alive && setState({ css, m: fontMetrics(font) }))
      .catch(() => alive && setState(null));
    return () => {
      alive = false;
    };
  }, [spec.font, spec.weight]); // eslint-disable-line react-hooks/exhaustive-deps
  return state;
}

/**
 * Edit lettering directly on the canvas: a text box set in the real font, sized and placed on
 * the text's baselines. Enter or clicking away keeps the text, Shift+Enter starts a new line,
 * Escape restores it.
 */
export function InlineTextEditor({ o, v, color, onDone }: { o: StitchObject; v: View; color: string; onDone(): void }) {
  const spec = o.text!;
  const [value, setValue] = useState(spec.content);
  const original = useRef(spec.content);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const done = useRef(false);
  const live = useLiveFont(spec);

  // Focus and select once, on open. (Re-selecting when the font arrives would eat typing.)
  useEffect(() => {
    const el = inputRef.current;
    el?.focus();
    el?.select();
  }, []);

  const finish = (revert: boolean) => {
    if (done.current) return;
    done.current = true;
    const s = useEditor.getState();
    if (revert) {
      if (value !== original.current) void applyTextSpec(o.id, { content: original.current }).catch(() => undefined);
    } else if (!value.trim()) {
      // Empty lettering is removed.
      s.select([o.id]);
      s.deleteSelected();
    }
    onDone();
  };

  const m = live?.m;
  const fontPx = m ? ((spec.height * m.unitsPerEm) / m.capHeight) * v.s : spec.height * 1.4 * v.s;
  const asc = m ? (m.ascender / m.unitsPerEm) * fontPx : fontPx * 0.9;
  const desc = m ? (-m.descender / m.unitsPerEm) * fontPx : fontPx * 0.25;
  const lines = value.split('\n');
  // One CSS line per text line, as far apart as the stitched baselines.
  const lineH = lines.length > 1 ? lineStep(spec) * v.s : asc + desc;
  // Where the first baseline sits inside its line box (half the leading, then the ascender).
  const firstBase = (lineH - (asc + desc)) / 2 + asc;
  const [bx, by] = toScreen(v, [spec.x, spec.y]);
  const letter = spec.spacing * v.s;
  const width = useMemo(() => {
    if (typeof document === 'undefined') return 100;
    const ctx = document.createElement('canvas').getContext('2d');
    if (!ctx) return 100;
    ctx.font = `${fontPx}px '${live?.css ?? 'sans-serif'}'`;
    const widest = Math.max(...value.split('\n').map((l) => ctx.measureText(l || ' ').width + letter * Math.max(0, l.length - 1)));
    return widest + fontPx * 0.4;
  }, [value, fontPx, letter, live?.css]);

  return (
    <textarea
      ref={inputRef}
      className="inline-text"
      aria-label="Edit text"
      title="Enter to finish · Shift+Enter for a new line"
      spellCheck={false}
      rows={lines.length}
      value={value}
      style={{
        left: bx - width / 2,
        top: by - firstBase,
        width,
        height: lineH * lines.length,
        fontSize: fontPx,
        lineHeight: `${lineH}px`,
        letterSpacing: letter,
        textAlign: spec.align ?? 'center',
        fontFamily: live ? `'${live.css}'` : 'var(--sb-font-sans)',
        color,
        // Turned lettering is edited turned, pivoting on the first baseline's center like its outlines.
        transform: spec.rotation ? `rotate(${-spec.rotation}deg)` : undefined,
        transformOrigin: `${width / 2}px ${firstBase}px`,
      }}
      onChange={(e) => {
        setValue(e.target.value);
        if (e.target.value.trim()) void applyTextSpec(o.id, { content: e.target.value }, `text-${o.id}`).catch(() => undefined);
      }}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === 'Enter' && !e.shiftKey && !e.altKey) {
          e.preventDefault();
          finish(false);
        }
        if (e.key === 'Escape') finish(true);
      }}
      onBlur={() => finish(false)}
      onPointerDown={(e) => e.stopPropagation()}
    />
  );
}

const WARPS: { value: TextWarp | 'none'; label: string }[] = [
  { value: 'none', label: 'None' },
  { value: 'arch', label: 'Arch' },
  { value: 'peak', label: 'Peak' },
  { value: 'bulge', label: 'Bulge' },
  { value: 'pinch', label: 'Pinch' },
  { value: 'wave', label: 'Wave' },
  { value: 'rise', label: 'Rise' },
  { value: 'fall', label: 'Fall' },
  { value: 'valley', label: 'Valley' },
  { value: 'bridge', label: 'Bridge' },
  { value: 'flag', label: 'Flag' },
  { value: 'cone', label: 'Cone' },
];

/** Lettering settings in the Properties panel: font, weight, size, spacing, thickness, arc. */
export function LetteringSection({ o, units }: { o: StitchObject; units: Units }) {
  const spec = o.text!;
  const fontBtn = useRef<HTMLButtonElement>(null);
  const [picker, setPicker] = useState<DOMRect | null>(null);
  const [busy, setBusy] = useState(false);
  const [catalog, setCatalog] = useState<FontEntry[] | null>(null);
  const live = useLiveFont(spec);

  useEffect(() => {
    let alive = true;
    void loadCatalog().then((c) => alive && setCatalog(c));
    return () => {
      alive = false;
    };
  }, []);

  const apply = async (patch: Partial<TextSpec>, key?: string) => {
    setBusy(true);
    try {
      await applyTextSpec(o.id, patch, key);
    } catch {
      /* toast shown by applyTextSpec */
    } finally {
      setBusy(false);
    }
  };

  const entry = catalog?.find((f) => f.id === spec.font);
  const weights = isGoogleFont(spec.font) ? entry?.weights ?? [spec.weight ?? 400] : [];
  const b = geometryBounds(o.geometry);
  const textWidth = b ? b.maxX - b.minX : 400;
  const arcMode = spec.path ? 'line' : spec.shape ?? (spec.arc === 0 ? 'straight' : spec.arc > 0 ? 'up' : 'down');
  const arcR = Math.abs(spec.arc) || Math.max(400, Math.round(textWidth / 10) * 10);
  const setMode = (m: string) => {
    if (m === 'line') return;
    // Leaving a line keeps the text where it was, straight.
    if (spec.path) return void apply({ path: undefined, pathBelow: undefined, shape: m === 'circle' || m === 'spiral' ? m : undefined, arc: m === 'straight' || m === 'circle' ? 0 : (m === 'down' ? -1 : 1) * arcR }, 'arcmode');
    if (m === 'circle') return void apply({ shape: 'circle' }, 'arcmode');
    if (m === 'spiral') return void apply({ shape: 'spiral', arc: arcR }, 'arcmode');
    void apply({ shape: undefined, arc: m === 'straight' ? 0 : (m === 'up' ? 1 : -1) * arcR }, 'arcmode');
  };

  return (
    <div className="lettering" role="group" aria-label="Lettering">
      <div className="prop-grid two">
        <span className="prop-label">Font</span>
        <button
          ref={fontBtn}
          className="btn tt-font"
          aria-haspopup="dialog"
          aria-label={`Font: ${fontDisplayName(spec.font, catalog)}`}
          onClick={() => setPicker(picker ? null : fontBtn.current!.getBoundingClientRect())}
        >
          <span style={{ fontFamily: live ? `'${live.css}'` : undefined }}>{fontDisplayName(spec.font, catalog)}</span>
          {busy ? <Spinner size={12} /> : <Icon name="chevron-down" small />}
        </button>
        {weights.length > 1 && (
          <>
            <span className="prop-label">Weight</span>
            <Select
              label="Font weight"
              value={String(spec.weight ?? nearestWeight(weights))}
              options={weights.map((w) => ({ value: String(w), label: String(w) }))}
              onChange={(w) => void apply({ weight: Number(w) })}
            />
          </>
        )}
      </div>
      <div className="prop-grid">
        <LenRow label="Height" name="Letter height" value={spec.height} min={30} max={1200} step={1} units={units} onChange={(v) => void apply({ height: v }, `h-${o.id}`)} />
        <LenRow label="Spacing" name="Letter spacing" value={spec.spacing} min={-50} max={200} step={1} units={units} onChange={(v) => void apply({ spacing: v }, `sp-${o.id}`)} />
        <LenRow
          label="Thickness"
          name="Letter thickness"
          value={spec.thickness ?? 0}
          min={-10}
          max={20}
          step={1}
          units={units}
          onChange={(v) => void apply({ thickness: v === 0 ? undefined : v }, `th-${o.id}`)}
        />
      </div>
      {textLines(spec).length > 1 && (
        <>
          <div className="prop-grid two">
          <span className="prop-label">Align</span>
          <SegmentedControl<'left' | 'center' | 'right'>
            label="Line alignment"
            value={spec.align ?? 'center'}
            options={[
              { value: 'left', label: 'Left' },
              { value: 'center', label: 'Center' },
              { value: 'right', label: 'Right' },
            ]}
            onChange={(a) => void apply({ align: a === 'center' ? undefined : a }, 'align')}
          />
          </div>
          <div className="prop-grid">
            <LenRow label="Lines" name="Line spacing" value={lineStep(spec)} min={Math.round(spec.height * 0.8)} max={Math.max(1500, spec.height * 4)} step={1} units={units} onChange={(v) => void apply({ lineSpacing: v }, `ls-${o.id}`)} />
          </div>
        </>
      )}
      <div className="prop-grid two">
        <label htmlFor="baseline" className="prop-label">
          Baseline
        </label>
        <Select
          id="baseline"
          value={arcMode}
          onChange={setMode}
          options={[
            { value: 'straight', label: 'Straight' },
            { value: 'up', label: 'Arc up' },
            { value: 'down', label: 'Arc down' },
            { value: 'circle', label: 'Circle' },
            { value: 'spiral', label: 'Spiral' },
            ...(spec.path ? [{ value: 'line', label: 'On a line' }] : []),
          ]}
        />
      </div>
      {spec.path && (
        <div className="prop-grid two">
          <span className="prop-label">Side</span>
          <SegmentedControl<'above' | 'below'>
            label="Side of the line"
            value={spec.pathBelow ? 'below' : 'above'}
            options={[
              { value: 'above', label: 'On top' },
              { value: 'below', label: 'Below' },
            ]}
            onChange={(v) => void apply({ pathBelow: v === 'below' || undefined }, 'side')}
          />
        </div>
      )}
      {(arcMode === 'up' || arcMode === 'down' || arcMode === 'spiral') && (
        <div className="prop-grid">
          <LenRow
            label="Radius"
            name={arcMode === 'spiral' ? 'Spiral radius' : 'Arc radius'}
            value={Math.abs(spec.arc)}
            min={150}
            max={3000}
            step={10}
            units={units}
            onChange={(v) => void apply({ arc: (spec.arc < 0 ? -1 : 1) * v }, `arc-${o.id}`)}
          />
        </div>
      )}
      <div className="prop-grid two">
        <label htmlFor="warp" className="prop-label">
          Warp
        </label>
        <Select<TextWarp | 'none'>
          id="warp"
          value={spec.warp ?? 'none'}
          options={WARPS}
          onChange={(w) => void apply(w === 'none' ? { warp: undefined } : { warp: w, warpAmount: spec.warpAmount ?? 50 }, 'warp')}
        />
      </div>
      {spec.warp && (
        <div className="prop-grid">
          <ParamRow
            label="Amount"
            value={spec.warpAmount ?? 50}
            min={-100}
            max={100}
            step={5}
            unit="%"
            decimals={0}
            numLabel="Warp amount in percent"
            onChange={(v) => void apply({ warpAmount: Math.round(v) }, `warpamt-${o.id}`)}
          />
        </div>
      )}
      <LetteringMore o={o} apply={apply} />
      <LetterTool spec={spec} units={units} id={o.id} apply={apply} />
      {picker && (
        <FontPicker
          value={spec.font}
          anchor={picker}
          onClose={() => setPicker(null)}
          onPick={(f) => {
            setPicker(null);
            void apply({ font: f.id, weight: f.category === 'builtin' ? undefined : nearestWeight(f.weights, spec.weight ?? 700) });
          }}
        />
      )}
    </div>
  );
}

type PartOrder = NonNullable<StitchObject['params']['partOrder']>;

/** Less common lettering settings, folded away: slant, vertical letters, sewing order. */
function LetteringMore({ o, apply }: { o: StitchObject; apply(patch: Partial<TextSpec>, key?: string): Promise<void> }) {
  const [open, setOpen] = useState(false);
  const spec = o.text!;
  const s = useEditor.getState();
  const shaped = !!(spec.path || spec.shape || spec.arc);
  return (
    <>
      <button type="button" className="disclosure" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? 'chevron-down' : 'chevron-right'} small />
        <span>
          <span className="d-title">More lettering</span>
          {!open && <span className="d-sub">Slant, letters stacked top to bottom, sewing order</span>}
        </span>
      </button>
      {open && (
        <div className="lettering-more">
          <div className="prop-grid">
            <ParamRow
              label="Slant"
              value={spec.slant ?? 0}
              min={-30}
              max={30}
              step={1}
              unit="°"
              decimals={0}
              numLabel="Slant in degrees"
              onChange={(v) => void apply({ slant: Math.round(v) || undefined }, `slant-${o.id}`)}
            />
          </div>
          {!shaped && (
            <div className="prop-line">
              <label className="prop-label" htmlFor="vertical">
                Letters top to bottom
              </label>
              <Switch id="vertical" label="Letters top to bottom" checked={!!spec.vertical} onChange={(v) => void apply({ vertical: v || undefined }, 'vertical')} />
            </div>
          )}
          {o.geometry.kind === 'compound' && o.geometry.parts.length > 1 && !o.locked && (
            <button
              type="button"
              className="btn small"
              title="Each letter becomes its own object (grouped), so you can give part of the lettering another color. The text can no longer be edited."
              onClick={() => {
                const n = s.splitIntoLetters(o.id);
                if (n) toast(`Split into ${n} parts. Click one, then pick a thread for it.`);
              }}
            >
              Split into letters (to color them separately)
            </button>
          )}
          {o.type === 'satin' && (
            <div className="prop-grid two">
              <label htmlFor="partorder" className="prop-label">
                Sew letters
              </label>
              <Select<PartOrder>
                id="partorder"
                value={o.params.partOrder ?? 'nearest'}
                onChange={(v) => s.setParams([o.id], { partOrder: v === 'nearest' ? undefined : v })}
                options={[
                  { value: 'nearest', label: 'Shortest path' },
                  { value: 'ltr', label: 'Left to right' },
                  { value: 'rtl', label: 'Right to left' },
                  { value: 'center', label: 'From the middle out' },
                ]}
              />
            </div>
          )}
        </div>
      )}
    </>
  );
}

/** One letter: pick a letter, then move, size or turn just that one (folded away until needed). */
function LetterTool({ spec, units, id, apply }: { spec: TextSpec; units: Units; id: string; apply(patch: Partial<TextSpec>, key?: string): Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [pick, setPick] = useState(0);
  const letters = textLetters(spec);
  const at = Math.min(pick, Math.max(0, letters.length - 1));
  const cur: LetterAdjust = spec.letters?.[at] ?? {};
  const changed = (a: LetterAdjust | null | undefined) => !!a && (!!a.dx || !!a.dy || (a.scale ?? 1) !== 1 || !!a.rotate);
  const set = (patch: LetterAdjust, key: string) => {
    const next: (LetterAdjust | null)[] = letters.map((_, i) => spec.letters?.[i] ?? null);
    const merged = { ...cur, ...patch };
    next[at] = changed(merged) ? merged : null;
    void apply({ letters: next.some(changed) ? next : undefined }, `${key}-${id}-${at}`);
  };
  return (
    <>
      <button className="disclosure" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? 'chevron-down' : 'chevron-right'} small />
        <span>
          <span className="d-title">One letter</span>
          {!open && <span className="d-sub">Move, size or turn a single letter</span>}
        </span>
      </button>
      {open && (
        <div className="letter-tool">
          <div className="letter-chips" role="group" aria-label="Letter to change">
            {letters.map((ch, i) =>
              ch.trim() ? (
                <button key={i} className={`letter-chip${changed(spec.letters?.[i]) ? ' changed' : ''}`} aria-pressed={i === at} aria-label={`Letter ${i + 1}: ${ch}`} onClick={() => setPick(i)}>
                  {ch}
                </button>
              ) : (
                <span key={i} className="letter-gap" aria-hidden="true" />
              ),
            )}
          </div>
          <div className="prop-grid">
            <LenRow label="Raise" name="Raise the letter" value={-(cur.dy ?? 0)} min={-200} max={200} step={1} units={units} onChange={(v) => set({ dy: -v || undefined }, 'ldy')} />
            <LenRow label="Shift" name="Shift the letter sideways" value={cur.dx ?? 0} min={-200} max={200} step={1} units={units} onChange={(v) => set({ dx: v || undefined }, 'ldx')} />
            <ParamRow label="Size" value={Math.round((cur.scale ?? 1) * 100)} min={40} max={250} step={5} unit="%" decimals={0} numLabel="Letter size in percent" onChange={(v) => set({ scale: Math.round(v) === 100 ? undefined : Math.round(v) / 100 }, 'lsc')} />
            <ParamRow label="Turn" value={cur.rotate ?? 0} min={-180} max={180} step={1} unit="°" decimals={0} numLabel="Letter turn in degrees" onChange={(v) => set({ rotate: Math.round(v) || undefined }, 'lrot')} />
          </div>
          {changed(cur) && (
            <button className="btn small" onClick={() => set({ dx: undefined, dy: undefined, scale: undefined, rotate: undefined }, 'lreset')}>
              Reset this letter
            </button>
          )}
        </div>
      )}
    </>
  );
}
