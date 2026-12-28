import { useState } from 'react';
import { Icon } from '../../components/Icon';
import { IconButton, NumberInput, Select, toast } from '../../components/ui';
import { MAX_OBJECT_SIZE } from '../../engine/plan';
import type { BackgroundKind, MirrorKind } from '../../model/arrange';
import { objectsBounds } from '../../model/transform';
import type { StitchObject, TextWarp } from '../../model/types';
import { fromDisplay, toDisplay, type Units } from '../../model/units';
import { selectedObjects, useEditor } from '../../store/editor';

/**
 * Exact size, position and turn for the selection. Position is the selection's center,
 * measured from the hoop center like the rulers (right and down are positive).
 */
export function SizeAndPosition({ sel, units }: { sel: StitchObject[]; units: Units }) {
  const [lockRatio, setLockRatio] = useState(true);
  const [turn, setTurn] = useState(15);
  const b = objectsBounds(sel);
  if (!b) return null;
  const s = useEditor.getState();
  const w = b.maxX - b.minX;
  const h = b.maxY - b.minY;
  const cx = (b.minX + b.maxX) / 2;
  const cy = (b.minY + b.maxY) / 2;
  const dec = units === 'mm' ? 1 : 2;
  const minLen = toDisplay(10, units);
  const maxLen = toDisplay(MAX_OBJECT_SIZE, units);
  const resize = (axis: 'w' | 'h', v: number) => {
    const now = axis === 'w' ? w : h;
    const want = fromDisplay(v, units);
    if (now <= 0 || want === Math.round(now)) return;
    let f = want / now;
    // Keep the other side inside the size limit when the proportions are locked.
    const other = axis === 'w' ? h : w;
    if (lockRatio && other * f > MAX_OBJECT_SIZE) f = MAX_OBJECT_SIZE / other;
    if (lockRatio) s.scaleSelected(f, f);
    else if (axis === 'w') s.scaleSelected(f, 1);
    else s.scaleSelected(1, f);
  };
  const moveTo = (axis: 'x' | 'y', v: number) => {
    const d = fromDisplay(v, units) - Math.round(axis === 'x' ? cx : cy);
    if (d) s.translateSelected(axis === 'x' ? d : 0, axis === 'y' ? d : 0);
  };
  const turnBy = (deg: number) => deg && s.rotateSelected(deg);
  return (
    <div className="xf-box" role="group" aria-label="Size and position">
      <label className="xf-field" title="Width">
        <span className="xf-l">W</span>
        <NumberInput label={`Width in ${units}`} value={toDisplay(w, units)} unit={units} decimals={dec} min={minLen} max={maxLen} onChange={(v) => resize('w', v)} />
      </label>
      <button
        type="button"
        className={`xf-lock${lockRatio ? ' on' : ''}`}
        aria-pressed={lockRatio}
        aria-label="Keep proportions"
        title={lockRatio ? 'Proportions kept: width and height change together' : 'Width and height change separately'}
        onClick={() => setLockRatio(!lockRatio)}
      >
        <Icon name={lockRatio ? 'lock-closed' : 'lock-open'} small />
      </button>
      <label className="xf-field" title="Height">
        <span className="xf-l">H</span>
        <NumberInput label={`Height in ${units}`} value={toDisplay(h, units)} unit={units} decimals={dec} min={minLen} max={maxLen} onChange={(v) => resize('h', v)} />
      </label>
      <label className="xf-field" title="Center, from the hoop center (right is positive)">
        <span className="xf-l">X</span>
        <NumberInput label={`Horizontal position in ${units}, from the hoop center`} value={toDisplay(cx, units)} unit={units} decimals={dec} onChange={(v) => moveTo('x', v)} />
      </label>
      <span />
      <label className="xf-field" title="Center, from the hoop center (down is positive)">
        <span className="xf-l">Y</span>
        <NumberInput label={`Vertical position in ${units}, from the hoop center`} value={toDisplay(cy, units)} unit={units} decimals={dec} onChange={(v) => moveTo('y', v)} />
      </label>
      {!lockRatio && sel.some((o) => o.text) && <p className="note xf-note">Stretching lettering keeps its look but it can no longer be edited as text.</p>}
      <div className="xf-turn">
        <IconButton icon="turn-left" label={`Turn left ${turn}°`} onClick={() => turnBy(turn)} />
        <label className="xf-field" title="How far each turn button turns. Drag the round handle above the selection to turn freely.">
          <span className="xf-l">∠</span>
          <NumberInput label="Turn step in degrees" value={turn} unit="°" decimals={turn % 1 ? 1 : 0} min={0.1} max={180} onChange={setTurn} />
        </label>
        <IconButton icon="turn-right" label={`Turn right ${turn}°`} onClick={() => turnBy(-turn)} />
      </div>
    </div>
  );
}

/** Size, flip, align, distribute, group and arranged copies for the selection. */
export function ArrangePanel({ readOnly }: { readOnly: boolean }) {
  const project = useEditor((s) => s.project)!;
  const selection = useEditor((s) => s.selection);
  const [count, setCount] = useState(6);
  const [radius, setRadius] = useState(300);
  const [rows, setRows] = useState(2);
  const [cols, setCols] = useState(3);
  const [gap, setGap] = useState(50);
  const [echoes, setEchoes] = useState(3);
  const [echoGap, setEchoGap] = useState(40);
  const [edge, setEdge] = useState(35);
  const [bridges, setBridges] = useState(0);
  const [bgKind, setBgKind] = useState<BackgroundKind>('stipple');
  const [bgMargin, setBgMargin] = useState(30);
  const [more, setMore] = useState(false);
  const [mirror, setMirror] = useState<MirrorKind>('side');
  const [mirrorGap, setMirrorGap] = useState(0);
  const [kaleido, setKaleido] = useState(6);
  const sel = selectedObjects({ project, selection });
  if (!sel.length || readOnly || sel.every((o) => o.type === 'stitches')) return null;
  const s = useEditor.getState();
  const units = project.units;
  const groups = new Set(sel.map((o) => o.group ?? o.id));
  const grouped = sel.some((o) => o.group);
  const locked = sel.some((o) => o.locked);
  const dec = units === 'mm' ? 1 : 2;
  return (
    <section className="props arrange" aria-labelledby="arrh">
      <div className="panel-head inline">
        <h2 id="arrh" className="label-caps">
          Arrange
        </h2>
      </div>
      <fieldset className="props-body" disabled={locked}>
        <SizeAndPosition sel={sel} units={units} />
        <div className="icon-row" role="toolbar" aria-label="Transform">
          <IconButton icon="flip-h" label="Flip horizontally" onClick={() => s.flipSelected('horizontal')} />
          <IconButton icon="flip-v" label="Flip vertically" onClick={() => s.flipSelected('vertical')} />
          <IconButton icon="turn-left" label="Turn left 90°" onClick={() => s.rotateSelected(90)} />
          {(groups.size >= 2 || grouped) && <span className="icon-sep" />}
          {groups.size >= 2 && <IconButton icon="group" label="Group" shortcut="⌘G" onClick={() => s.groupSelected()} />}
          {grouped && <IconButton icon="ungroup" label="Ungroup" shortcut="⇧⌘G" onClick={() => s.ungroupSelected()} />}
        </div>
        <div className="icon-row" role="toolbar" aria-label={groups.size >= 2 ? 'Align' : 'Align to hoop'}>
          <IconButton icon="align-left" label="Align left" onClick={() => s.alignSelected('left')} />
          <IconButton icon="align-center" label="Align centers" onClick={() => s.alignSelected('center')} />
          <IconButton icon="align-right" label="Align right" onClick={() => s.alignSelected('right')} />
          <IconButton icon="align-top" label="Align top" onClick={() => s.alignSelected('top')} />
          <IconButton icon="align-middle" label="Align middles" onClick={() => s.alignSelected('middle')} />
          <IconButton icon="align-bottom" label="Align bottom" onClick={() => s.alignSelected('bottom')} />
          {groups.size >= 3 && (
            <>
              <span className="icon-sep" />
              <IconButton icon="distribute-h" label="Distribute horizontally" onClick={() => s.distributeSelected('horizontal')} />
              <IconButton icon="distribute-v" label="Distribute vertically" onClick={() => s.distributeSelected('vertical')} />
            </>
          )}
        </div>
        <button type="button" className="disclosure" aria-expanded={more} onClick={() => setMore(!more)}>
          <Icon name={more ? 'chevron-down' : 'chevron-right'} small />
          <span>
            <span className="d-title">Copies and backgrounds</span>
            {!more && <span className="d-sub">Mirror, around a circle, in a grid, echo lines, patch edge, quilted background</span>}
          </span>
        </button>
        {more && (
        <>
        <div className="copy-row">
          <span className="prop-label">Mirror</span>
          <Select<MirrorKind>
            label="Mirror copies"
            value={mirror}
            onChange={setMirror}
            options={[
              { value: 'side', label: 'Right' },
              { value: 'below', label: 'Below' },
              { value: 'four', label: '4 ways' },
              { value: 'kaleidoscope', label: 'Mandala' },
            ]}
          />
          {mirror === 'kaleidoscope' ? (
            <NumberInput label="Mandala repeats around the hoop center" value={kaleido} decimals={0} min={2} max={24} unit="×" onChange={(v) => setKaleido(Math.round(v))} />
          ) : (
            <NumberInput label="Gap between the halves" value={toDisplay(mirrorGap, units)} decimals={dec} min={0} max={toDisplay(500, units)} unit={units} onChange={(v) => setMirrorGap(fromDisplay(v, units))} />
          )}
          <IconButton
            icon="flip-h"
            label={mirror === 'kaleidoscope' ? 'Mandala: repeat it and its mirror image around the hoop center' : 'Add mirrored copies'}
            onClick={() => s.mirrorSelected(mirror, mirrorGap, kaleido)}
          />
        </div>
        <div className="copy-row">
          <span className="prop-label">Circle</span>
          <NumberInput label="Copies around the circle" value={count} decimals={0} min={2} max={60} unit="×" onChange={(v) => setCount(Math.round(v))} />
          <NumberInput label="Circle radius" value={toDisplay(radius, units)} decimals={dec} min={toDisplay(10, units)} max={toDisplay(3000, units)} unit={units} onChange={(v) => setRadius(fromDisplay(v, units))} />
          <IconButton icon="copy-circle" label="Copy around a circle" onClick={() => s.copyAroundCircle(count, radius)} />
        </div>
        <div className="copy-row">
          <span className="prop-label">Grid</span>
          <div className="rc">
            <NumberInput label="Grid rows" value={rows} decimals={0} min={1} max={30} onChange={(v) => setRows(Math.round(v))} />
            <span className="meta">×</span>
            <NumberInput label="Grid columns" value={cols} decimals={0} min={1} max={30} onChange={(v) => setCols(Math.round(v))} />
          </div>
          <NumberInput label="Grid gap" value={toDisplay(gap, units)} decimals={dec} min={0} max={toDisplay(1000, units)} unit={units} onChange={(v) => setGap(fromDisplay(v, units))} />
          <IconButton icon="copy-grid" label="Copy in a grid" onClick={() => s.copyInGrid(rows, cols, gap, gap)} />
        </div>
        <div className="copy-row">
          <span className="prop-label">Echo</span>
          <NumberInput label="Echo lines" value={echoes} decimals={0} min={1} max={30} unit="×" onChange={(v) => setEchoes(Math.round(v))} />
          <NumberInput label="Echo spacing" value={toDisplay(echoGap, units)} decimals={dec} min={toDisplay(10, units)} max={toDisplay(300, units)} unit={units} onChange={(v) => setEchoGap(fromDisplay(v, units))} />
          <IconButton icon="echo" label="Add echo lines" onClick={() => s.addEcho(echoes, echoGap)} />
        </div>
        <div className="copy-row">
          <span className="prop-label">Edge</span>
          <NumberInput label="Patch edge width" value={toDisplay(edge, units)} decimals={dec} min={toDisplay(20, units)} max={toDisplay(80, units)} unit={units} onChange={(v) => setEdge(fromDisplay(v, units))} />
          <span />
          <button type="button" className="btn small" title="A merrow (overlocked) edge around the outside of the selection" onClick={() => s.addPatchEdge(edge)}>
            Patch edge
          </button>
        </div>
        <div className="copy-row">
          <span className="prop-label">Cutwork</span>
          <NumberInput label="Bridges in each cut" value={bridges} decimals={0} min={0} max={12} unit="×" onChange={(v) => setBridges(Math.round(v))} />
          <span />
          <button
            type="button"
            className="btn small"
            title="The selection becomes cut lines for a set of four cutting needles; bridges hold the piece in place"
            onClick={() => s.cutSelected(bridges) || toast('Select a shape or a line to cut along.', 'error')}
          >
            Cut lines
          </button>
        </div>
        <div className="copy-row">
          <span className="prop-label">Fill</span>
          <Select<BackgroundKind>
            label="Background pattern"
            value={bgKind}
            onChange={setBgKind}
            options={[
              { value: 'stipple', label: 'Stipple' },
              { value: 'echo', label: 'Echo' },
              { value: 'cross', label: 'Cross-hatch' },
              { value: 'lines', label: 'Lines' },
            ]}
          />
          <NumberInput label="Background margin" value={toDisplay(bgMargin, units)} decimals={dec} min={0} max={toDisplay(300, units)} unit={units} onChange={(v) => setBgMargin(fromDisplay(v, units))} />
          <IconButton icon="background" label="Fill the hoop around the selection" onClick={() => s.addBackground(bgKind, bgMargin)} />
        </div>
        </>
        )}
        {sel.some((o) => !o.text && o.type !== 'stitches') && <ShapeBend />}
      </fieldset>
    </section>
  );
}

const ENVELOPES: { value: TextWarp | 'globe'; label: string }[] = [
  { value: 'globe', label: '3D globe (wrap round a ball)' },
  { value: 'arch', label: 'Arch' },
  { value: 'valley', label: 'Valley' },
  { value: 'bulge', label: 'Bulge' },
  { value: 'pinch', label: 'Pinch' },
  { value: 'wave', label: 'Wave' },
  { value: 'flag', label: 'Flag' },
  { value: 'rise', label: 'Rise' },
  { value: 'fall', label: 'Fall' },
  { value: 'peak', label: 'Peak' },
  { value: 'bridge', label: 'Bridge' },
  { value: 'cone', label: 'Cone' },
];

/** Slant and envelope for shapes (lettering has its own Slant and Warp), folded away. */
function ShapeBend() {
  const [open, setOpen] = useState(false);
  const [slant, setSlant] = useState(15);
  const [warp, setWarp] = useState<TextWarp | 'globe'>('arch');
  const [amount, setAmount] = useState(40);
  const s = useEditor.getState();
  return (
    <>
      <button type="button" className="disclosure" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? 'chevron-down' : 'chevron-right'} small />
        <span>
          <span className="d-title">Slant and envelope</span>
          {!open && <span className="d-sub">Lean shapes sideways, bend them in an arch, wave, bulge, or wrap them round a ball</span>}
        </span>
      </button>
      {open && (
        <>
          <div className="copy-row">
            <span className="prop-label">Slant</span>
            <NumberInput label="Slant in degrees (positive leans right)" value={slant} decimals={0} min={-60} max={60} unit="°" onChange={(v) => setSlant(Math.round(v))} />
            <span />
            <button type="button" className="btn small" onClick={() => s.slantSelected(slant)}>
              Lean
            </button>
          </div>
          <div className="copy-row">
            <span className="prop-label">Bend</span>
            <Select<TextWarp | 'globe'> label="Envelope shape" value={warp} onChange={setWarp} options={ENVELOPES} />
            <NumberInput label="Envelope amount in percent" value={amount} decimals={0} min={-100} max={100} unit="%" onChange={(v) => setAmount(Math.round(v))} />
            <button type="button" className="btn small" onClick={() => s.envelopeSelected(warp, amount)}>
              Bend
            </button>
          </div>
        </>
      )}
    </>
  );
}
