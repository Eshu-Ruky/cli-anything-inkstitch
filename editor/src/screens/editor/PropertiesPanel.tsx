import { useState } from 'react';
import { usesKeptStitches } from '../../engine/kept';
import { Icon } from '../../components/Icon';
import { IconButton, NumberInput, ParamRow, SegmentedControl, Select, Switch, toast } from '../../components/ui';
import { resolveParams } from '../../engine/objects';
import { appliqueCutDxf, appliqueCutPlt, appliqueCutSvg, appliquePatternPdf } from '../../export/cutFile';
import { downloadBytes } from '../../export/export';
import { slugify } from '../../model/project';
import { ANGLED_PATTERNS, OPEN_PATTERNS } from '../../engine/patterns';
import { areasOf, pathsOf } from '../../engine/geom';
import { objectsBounds, satinWidth } from '../../model/transform';
import type { FillPattern, FillTexture, RunStyle, StitchObject, StitchType, UnderlayType } from '../../model/types';
import { fmtLen, fromDisplay, toDisplay } from '../../model/units';
import { FABRIC_ADVICE, FABRICS, getFabric, HOOPS, LONG_HOOPS, hoopLabel, MACHINES, UNDERLAY_OPTIONS } from '../../presets';
import { MotifGrid } from '../../components/MotifGrid';
import { motifFor } from '../../engine/motifs';
import { ThreadPicker } from '../../components/ThreadPicker';
import { LenRow } from './PanelRows';
import { KNOT_MAX, KNOT_MIN } from '../../engine/knots';
import { isCut } from '../../model/cutwork';
import type { ShapeKind } from './drawTools';
import { ShadowTool } from './ShadowTool';
import { gridSizes } from './snap';
import { LetteringSection } from './TextTools';
import { addMonogram, putTextOnLine, type MonogramStyle } from './textOps';
import { MONOGRAM_BORDERS, MONOGRAM_ORNAMENTS, type MonogramBorder, type MonogramOrnament } from '../../model/monogram';
import { selectedObjects, useEditor } from '../../store/editor';
import { hasHoles } from '../../model/envelope';
import { TRAVEL_STITCH_MAX, TRIM_ABOVE } from '../../engine/plan';
import { loadStyles, saveStyle, type SavedStyle } from '../../model/savedStyles';

/** Settings of the selected object(s); nothing when nothing is selected. */
export function PropertiesPanel({ readOnly }: { readOnly: boolean }) {
  const project = useEditor((s) => s.project)!;
  const selection = useEditor((s) => s.selection);
  const sel = selectedObjects({ project, selection });
  if (sel.length === 0) return null;
  if (sel.length > 1) return <MultiSelection objects={sel} readOnly={readOnly} />;
  return <ObjectProperties o={sel[0]} readOnly={readOnly} />;
}

/** Options of the active drawing tool (only tools that have any). */
export function ToolOptions() {
  const tool = useEditor((s) => s.tool);
  const shapeKind = useEditor((s) => s.shapeKind);
  if (tool === 'lettering') return <MonogramOptions />;
  if (tool === 'fill') return <FillToolOptions />;
  if (tool !== 'shapes') return null;
  return (
    <section className="props tool-options" aria-labelledby="toolh">
      <div className="panel-head inline">
        <h2 id="toolh" className="label-caps">
          Shapes
        </h2>
      </div>
      <SegmentedControl<ShapeKind>
        label="Shape"
        grid
        value={shapeKind}
        onChange={(k) => useEditor.getState().setShapeKind(k)}
        options={[
          { value: 'rect', label: 'Rectangle' },
          { value: 'ellipse', label: 'Ellipse' },
          { value: 'eyelet', label: 'Eyelet' },
          { value: 'buttonhole', label: 'Buttonhole' },
          { value: 'knot', label: 'French knot' },
        ]}
      />
      {(shapeKind === 'eyelet' || shapeKind === 'buttonhole' || shapeKind === 'knot') && (
        <p className="prop-hint">
          {shapeKind === 'knot' ? 'Click to put a knot there, or drag a box for a bigger or smaller one. For a row of knots, draw a line and pick French knots as its style.' : shapeKind === 'eyelet' ? 'Drag a box: a satin ring round a hole. Cut the hole open after sewing.' : 'Drag a box as long as the button: two satin bars and a bar tack at each end. Cut the slit open after sewing.'}
        </p>
      )}
    </section>
  );
}

/** What to use with the design's fabric: stabilizer, needle, topping (folded by default). */
function FabricAdviceCard({ fabric }: { fabric: string }) {
  const [open, setOpen] = useState(false);
  const a = FABRIC_ADVICE[fabric];
  if (!a) return null;
  return (
    <div className="fabric-advice">
      <button className="link-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? 'chevron-down' : 'chevron-right'} small />
        What to use with this fabric
      </button>
      {open && (
        <dl className="advice-list">
          <dt>Stabilizer</dt>
          <dd>{a.stabilizer}</dd>
          <dt>Needle</dt>
          <dd>{a.needle}</dd>
          <dt>Topping</dt>
          <dd>{a.topping}</dd>
          <dt>Tip</dt>
          <dd>{a.tip}</dd>
        </dl>
      )}
      {open && (
        <button
          className="btn small block"
          title="A light open mesh sewn first under the whole design, so loops and pile lie flat"
          onClick={() => {
            if (!useEditor.getState().addLaydown(getFabric(fabric).color)) toast('Add something to the design first.', 'info');
          }}
        >
          Add laydown under the design
        </button>
      )}
    </div>
  );
}

/** Fill tool: draw a shape, or click inside lines and shapes to fill the area they close off. */
function FillToolOptions() {
  const mode = useEditor((s) => s.fillMode);
  return (
    <section className="props tool-options" aria-labelledby="toolh">
      <div className="panel-head inline">
        <h2 id="toolh" className="label-caps">
          Fill
        </h2>
      </div>
      <SegmentedControl<'draw' | 'area'>
        label="Fill tool"
        grid
        value={mode}
        onChange={(m) => useEditor.getState().setFillMode(m)}
        options={[
          { value: 'draw', label: 'Draw a shape' },
          { value: 'area', label: 'Click an area' },
        ]}
      />
      {mode === 'area' && <p className="meta tool-note">Click inside lines or shapes to fill the space they close in. Shapes inside it are left out.</p>}
    </section>
  );
}

/** Copy one object's stitch settings, paste them onto the selection (⌥⌘C / ⌥⌘V). */
function StyleButtons({ ids, copyFrom, disabled }: { ids: string[]; copyFrom?: string; disabled?: boolean }) {
  const copied = useEditor((s) => s.copiedStyle);
  const s = useEditor.getState();
  const fromHere = !!copyFrom && copied?.fromId === copyFrom;
  return (
    <span className="head-acts">
      {copyFrom && (
        <IconButton
          icon="copy"
          size="xs"
          label="Copy stitch settings"
          hint="Then select other objects and paste"
          shortcut="⌥⌘C"
          onClick={() => {
            s.copyStyleFrom(copyFrom);
            toast('Stitch settings copied. Select other objects and paste.');
          }}
        />
      )}
      {copied && !fromHere && (
        <IconButton
          icon="paste"
          size="xs"
          label="Paste stitch settings"
          hint={`From ${copied.fromName}`}
          shortcut="⌥⌘V"
          disabled={disabled}
          onClick={() => s.pasteStyleTo(ids)}
        />
      )}
    </span>
  );
}

function downloadCutFile(objs: StitchObject[], kind: 'svg' | 'dxf' | 'plt' | 'pdf') {
  const base = `${slugify(objs[0].name)}-cut`;
  if (kind === 'pdf') {
    void appliquePatternPdf(objs, objs[0].name).then((pdf) => pdf && downloadBytes(pdf, `${slugify(objs[0].name)}-pieces-mirrored.pdf`, 'application/pdf'));
    return;
  }
  const text = kind === 'svg' ? appliqueCutSvg(objs) : kind === 'dxf' ? appliqueCutDxf(objs) : appliqueCutPlt(objs);
  if (text) downloadBytes(text, `${base}.${kind}`, kind === 'svg' ? 'image/svg+xml' : kind === 'dxf' ? 'application/dxf' : 'application/vnd.hp-hpgl');
}

const FILL_PATTERNS: { value: FillPattern; label: string }[] = [
  { value: 'rows', label: 'Tatami rows' },
  { value: 'radial', label: 'Radial' },
  { value: 'spiral', label: 'Spiral' },
  { value: 'circles', label: 'Concentric circles' },
  { value: 'net', label: 'Net' },
  { value: 'zigzag-net', label: 'Zigzag net' },
  { value: 'cross', label: 'Cross-hatch' },
  { value: 'lines', label: 'Lines' },
  { value: 'motif', label: 'Motif' },
  { value: 'stipple', label: 'Stipple' },
  { value: 'echo', label: 'Echo' },
  { value: 'x-stitch', label: 'Cross stitch' },
  { value: 'tartan', label: 'Tartan (plaid stripes)' },
  { value: 'hexagon', label: 'Honeycomb' },
  { value: 'ripple', label: 'Ripple' },
  { value: 'knots', label: 'French knots' },
];

const RUN_STYLES: { value: RunStyle; label: string }[] = [
  { value: 'single', label: 'Single' },
  { value: 'triple', label: 'Triple (bean)' },
  { value: 'back', label: 'Backstitch' },
  { value: 'hand', label: 'Hand stitch' },
  { value: 'stem', label: 'Stem' },
  { value: 'chain', label: 'Chain' },
  { value: 'candlewick', label: 'Candlewick' },
  { value: 'e', label: 'E stitch' },
  { value: 'v', label: 'V stitch' },
  { value: 'motif', label: 'Motif' },
  { value: 'couch', label: 'Couching (over a cord)' },
  { value: 'rope2', label: 'Rope, 2 strands' },
  { value: 'rope3', label: 'Rope, 3 strands' },
  { value: 'knot', label: 'French knots' },
];
/** Only cut lines have this one: they are made with Cut lines, one for each needle. */
const CUT_STYLE: { value: RunStyle; label: string } = { value: 'cut', label: 'Cut line' };

type SatinStyle = NonNullable<StitchObject['params']['satinStyle']>;

function MonogramOptions() {
  const units = useEditor((s) => s.project!.units);
  const [initials, setInitials] = useState('ABC');
  const [style, setStyle] = useState<MonogramStyle>('classic');
  const [height, setHeight] = useState(250);
  const [ornament, setOrnament] = useState<MonogramOrnament>('none');
  const [border, setBorder] = useState<MonogramBorder>('none');
  const [busy, setBusy] = useState(false);
  const add = async () => {
    setBusy(true);
    try {
      await addMonogram(initials, style, height, undefined, { ornament, border });
      useEditor.getState().setTool('select');
    } catch {
      toast('Could not load the lettering font.', 'error');
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="props tool-options" aria-labelledby="monoh">
      <div className="panel-head inline">
        <h2 id="monoh" className="label-caps">
          Monogram
        </h2>
      </div>
      <div className="props-body">
        <div className="prop-grid two">
          <label htmlFor="mono" className="prop-label">
            Initials
          </label>
          <input id="mono" className="input" maxLength={3} value={initials} onChange={(e) => setInitials(e.target.value.toUpperCase())} onKeyDown={(e) => e.stopPropagation()} />
          <span className="prop-label">Style</span>
          <SegmentedControl<MonogramStyle>
            label="Monogram style"
            grid
            value={style}
            onChange={setStyle}
            options={[
              { value: 'classic', label: 'Classic' },
              { value: 'block', label: 'Block' },
            ]}
          />
          <label htmlFor="mono-orn" className="prop-label">
            Ornament
          </label>
          <Select<MonogramOrnament> id="mono-orn" value={ornament} options={MONOGRAM_ORNAMENTS} onChange={setOrnament} />
          <label htmlFor="mono-border" className="prop-label">
            Border
          </label>
          <Select<MonogramBorder> id="mono-border" value={border} options={MONOGRAM_BORDERS} onChange={setBorder} />
        </div>
        <div className="prop-grid">
          <LenRow label="Height" name="Monogram height" value={height} min={60} max={1200} step={5} units={units} onChange={setHeight} />
        </div>
        <button className="btn block" disabled={busy || !initials.trim()} onClick={() => void add()}>
          Add monogram
        </button>
      </div>
    </section>
  );
}

function ObjectProperties({ o, readOnly }: { o: StitchObject; readOnly: boolean }) {
  const project = useEditor((s) => s.project)!;
  const [advanced, setAdvanced] = useState(false);
  const s = useEditor.getState();
  const units = project.units;
  const r = resolveParams(o, project.fabricPreset);
  const closed = areasOf(o.geometry).length > 0;
  const ids = [o.id];
  const disabled = o.locked;

  if (o.type === 'stitches') {
    return (
      <section className="props" aria-labelledby="proph">
        <div className="panel-head inline">
          <h2 id="proph" className="label-caps">
            Properties
          </h2>
          <span className="meta">{o.name}</span>
        </div>
        <ThreadRow ids={ids} value={o.thread} />
      </section>
    );
  }

  const types: { value: StitchType; label: string; disabled?: boolean }[] = [
    { value: 'run', label: 'Run' },
    { value: 'satin', label: 'Satin' },
    { value: 'tatami', label: 'Tatami', disabled: !closed && o.geometry.kind !== 'satin' },
    { value: 'contour', label: 'Contour', disabled: !closed && o.geometry.kind !== 'satin' },
  ];
  if (closed && !o.text) types.push({ value: 'applique', label: 'Appliqué' });

  return (
    <section className="props" aria-labelledby="proph">
      <div className="panel-head inline">
        <h2 id="proph" className="label-caps">
          Properties
        </h2>
        <span className="meta ellipsis">{o.name}</span>
        {!readOnly && <StyleButtons ids={ids} copyFrom={o.id} disabled={disabled} />}
      </div>
      {disabled && (
        <p className="note locked-note">
          <Icon name="lock-closed" small /> Locked
        </p>
      )}
      {o.kept && <KeptNote o={o} readOnly={readOnly} />}
      <fieldset disabled={disabled || readOnly} className="props-body">
        <SegmentedControl<StitchType>
          label="Stitch type"
          grid
          value={o.type}
          options={types}
          onChange={(t) => s.setObjectType(ids, t)}
        />
        {o.geometry.kind === 'polyline' && o.geometry.points.length >= 3 && (
          <button className="btn small block" title="Join the end back to the start, so the line becomes a shape you can fill" onClick={() => s.closeShapes(ids)}>
            Close shape
          </button>
        )}
        {o.geometry.kind === 'polyline' && !o.text && (
          <button className="btn small block" title="Keep clicking points from where the line ends; double-click or press Enter to finish" onClick={() => s.continueLine(o.id)}>
            Continue the line
          </button>
        )}
        {o.text && <LetteringSection o={o} units={units} />}
        <ThreadRow ids={ids} value={o.thread} />
        {o.type === 'tatami' && (
          <div className="prop-grid two">
            <label htmlFor="pattern" className="prop-label">
              Pattern
            </label>
            <div className={r.fillPattern === 'stipple' || r.fillPattern === 'tartan' || r.fillPattern === 'knots' ? 'select-with-btn' : undefined}>
              <Select<FillPattern> id="pattern" value={r.fillPattern} options={FILL_PATTERNS} onChange={(v) => s.setParams(ids, { fillPattern: v })} />
              {r.fillPattern === 'stipple' && <IconButton icon="rotate" label="New meander" onClick={() => s.setParams(ids, { seed: r.seed + 1 })} />}
              {r.fillPattern === 'knots' && <IconButton icon="rotate" label="Scatter the knots another way" onClick={() => s.setParams(ids, { seed: r.seed + 1 })} />}
              {r.fillPattern === 'tartan' && (
                <IconButton icon="rotate" label="Other stripes (for a copy in another color, so the colors weave a plaid)" onClick={() => s.setParams(ids, { seed: (r.seed % 3) + 1 })} />
              )}
            </div>
          </div>
        )}
        <div className="prop-grid">
          {o.type === 'tatami' && (
            <>
              {r.fillPattern === 'rows' && !!o.carve?.length && (
                <>
                  <span className="prop-label">Carving</span>
                  <span className="meta">
                    {o.carve.length} carved {o.carve.length === 1 ? 'line' : 'lines'}
                  </span>
                  <button className="btn small" onClick={() => s.clearCarve(ids)}>
                    Remove
                  </button>
                </>
              )}
              {r.fillPattern === 'rows' && o.guide ? (
                <>
                  <span className="prop-label">Angle</span>
                  <span className="meta">Rows follow a line</span>
                  <button className="btn small" onClick={() => s.clearGuide(ids)}>
                    Straighten
                  </button>
                </>
              ) : ANGLED_PATTERNS.includes(r.fillPattern) && (
                <ParamRow
                  label="Angle"
                  value={r.angleDeg}
                  min={0}
                  max={180}
                  step={1}
                  unit="°"
                  decimals={0}
                  numLabel="Angle in degrees"
                  onChange={(v) => s.setParams(ids, { angleDeg: Math.round(v) }, 'angle')}
                />
              )}
              {r.fillPattern === 'motif' ? (
                <LenRow label="Row gap" name="Motif row gap" value={r.patternSpacing} min={0} max={100} step={1} units={units} onChange={(v) => s.setParams(ids, { patternSpacing: v }, 'patternSpacing')} />
              ) : r.fillPattern === 'x-stitch' ? (
                <LenRow label="Cell size" name="Cross stitch cell size" value={r.patternSpacing} min={10} max={80} step={1} units={units} onChange={(v) => s.setParams(ids, { patternSpacing: v }, 'patternSpacing')} />
              ) : OPEN_PATTERNS.includes(r.fillPattern) ? (
                <LenRow label="Spacing" name="Pattern spacing" value={r.patternSpacing} min={10} max={r.fillPattern === 'knots' ? 200 : 100} step={1} units={units} onChange={(v) => s.setParams(ids, { patternSpacing: v }, 'patternSpacing')} />
              ) : (
                <LenRow label={r.trapunto ? 'Row gap' : 'Density'} name="Row spacing" value={r.rowSpacing} min={r.trapunto ? 10 : 2} max={r.trapunto ? 60 : 10} step={r.trapunto ? 1 : 0.5} units={units} onChange={(v) => s.setParams(ids, { rowSpacing: v }, 'rowSpacing')} />
              )}
              {r.fillPattern === 'knots' ? (
                <LenRow label="Knot size" name="Knot size" value={r.styleWidth} min={KNOT_MIN} max={KNOT_MAX} step={1} units={units} onChange={(v) => s.setParams(ids, { styleWidth: v }, 'styleWidth')} />
              ) : (
                <LenRow label="Stitch length" name="Stitch length" value={r.stitchLength} min={10} max={70} step={1} units={units} onChange={(v) => s.setParams(ids, { stitchLength: v }, 'stitchLength')} />
              )}
            </>
          )}
          {o.type === 'contour' && (
            <>
              <LenRow label="Spacing" name="Contour spacing" value={r.contourSpacing} min={2} max={20} step={0.5} units={units} onChange={(v) => s.setParams(ids, { contourSpacing: v }, 'contourSpacing')} />
              <LenRow label="Stitch length" name="Stitch length" value={r.stitchLength} min={10} max={70} step={1} units={units} onChange={(v) => s.setParams(ids, { stitchLength: v }, 'stitchLength')} />
            </>
          )}
          {o.type === 'run' && r.runStyle !== 'knot' && r.runStyle !== 'cut' && (
            <LenRow label="Stitch length" name="Stitch length" value={r.stitchLength} min={10} max={70} step={1} units={units} onChange={(v) => s.setParams(ids, { stitchLength: v }, 'stitchLength')} />
          )}
          {o.type === 'satin' && (o.geometry.kind === 'satin' || o.geometry.kind === 'polyline') && (
            <LenRow
              label="Width"
              name="Satin width"
              value={satinWidth(o) ?? r.width}
              min={10}
              max={100}
              step={1}
              units={units}
              onChange={(v) => s.setSatinWidth(ids, v, 'satinWidth')}
            />
          )}
          {o.type === 'applique' && (o.params.coverStyle ?? 'satin') !== 'none' && (
            <LenRow label="Cover width" name="Cover width" value={r.width} min={10} max={60} step={1} units={units} onChange={(v) => s.setParams(ids, { width: v }, 'width')} />
          )}
          {(o.type === 'satin' || (o.type === 'applique' && (o.params.coverStyle ?? 'satin') === 'satin')) && (
            <LenRow label="Density" name="Satin spacing" value={r.density} min={2} max={10} step={0.5} units={units} onChange={(v) => s.setParams(ids, { density: v }, 'density')} />
          )}
        </div>
        {o.type === 'run' && (
          <>
            <div className="prop-grid two">
              <label htmlFor="runstyle" className="prop-label">
                Style
              </label>
              <Select<RunStyle>
                id="runstyle"
                value={r.runStyle}
                options={r.runStyle === 'cut' ? [...RUN_STYLES, CUT_STYLE] : RUN_STYLES}
                onChange={(v) => s.setParams(ids, { runStyle: v, repeats: v === 'triple' ? 3 : 1 })}
              />
            </div>
            {r.runStyle !== 'single' && r.runStyle !== 'triple' && r.runStyle !== 'back' && r.runStyle !== 'hand' && r.runStyle !== 'motif' && r.runStyle !== 'cut' && (
              <div className="prop-grid">
                <LenRow
                  label={r.runStyle === 'candlewick' || r.runStyle === 'knot' ? 'Knot size' : 'Width'}
                  name={r.runStyle === 'candlewick' || r.runStyle === 'knot' ? 'Knot size' : 'Stitch width'}
                  value={r.styleWidth}
                  min={r.runStyle === 'knot' ? KNOT_MIN : 10}
                  max={KNOT_MAX}
                  step={1}
                  units={units}
                  onChange={(v) => s.setParams(ids, { styleWidth: v }, 'styleWidth')}
                />
                {(r.runStyle === 'candlewick' || r.runStyle === 'knot') && (
                  <LenRow label="Spacing" name="Knot spacing" value={r.knotSpacing} min={20} max={200} step={5} units={units} onChange={(v) => s.setParams(ids, { knotSpacing: v }, 'knotSpacing')} />
                )}
              </div>
            )}
            {r.runStyle === 'cut' && <CutOptions objects={[o]} />}
          </>
        )}
        {o.type === 'tatami' && r.fillPattern === 'ripple' && (
          <div className="prop-line">
            <span className="prop-label">Center</span>
            <span className="meta">{o.center ? 'Moved' : 'Drag the dot to move it'}</span>
            {o.center && (
              <button className="btn small" onClick={() => s.setRippleCenter(o.id, null)}>
                Back to the middle
              </button>
            )}
          </div>
        )}
        {o.type === 'tatami' && r.fillPattern !== 'knots' && r.fillPattern !== 'x-stitch' && r.fillPattern !== 'ripple' && (
          <>
            <div className="prop-line">
              <label className="prop-label" htmlFor="trapunto">
                Trapunto (open rows)
              </label>
              <Switch
                id="trapunto"
                label="Trapunto (open rows)"
                checked={r.trapunto}
                onChange={(v) => s.setParams(ids, OPEN_PATTERNS.includes(r.fillPattern) ? { trapunto: v || undefined } : { trapunto: v || undefined, rowSpacing: undefined })}
              />
            </div>
            {r.trapunto && <p className="meta prop-note">The fabric shows between the rows. No underlay, and the thread goes from row to row round the edge, never across the shape.</p>}
          </>
        )}
        {((o.type === 'tatami' && r.fillPattern === 'motif') || (o.type === 'run' && r.runStyle === 'motif')) && (
          <>
            <MotifGrid value={r.motif} onChange={(m) => s.setParams(ids, { motif: m })} own={o.params.ownMotif ? motifFor('own', o.params.ownMotif) : undefined} />
            {!o.params.ownMotif && <p className="meta small-note">Your own motif: draw a line, select it with this object, then choose “Use the line as the motif”.</p>}
            <div className="prop-grid">
              <LenRow label="Motif size" name="Motif size" value={r.motifSize} min={20} max={300} step={1} units={units} onChange={(v) => s.setParams(ids, { motifSize: v }, 'motifSize')} />
            </div>
          </>
        )}
        {o.type === 'applique' && (
          <div className="prop-grid two">
            <label htmlFor="tack" className="prop-label">
              Tack-down
            </label>
            <Select<'run' | 'zigzag'>
              id="tack"
              value={o.params.tackdown ?? 'run'}
              options={[
                { value: 'run', label: 'Run' },
                { value: 'zigzag', label: 'Zigzag' },
              ]}
              onChange={(v) => s.setParams(ids, { tackdown: v })}
            />
            <label htmlFor="cover" className="prop-label">
              Cover
            </label>
            <Select<NonNullable<StitchObject['params']['coverStyle']>>
              id="cover"
              value={o.params.coverStyle ?? 'satin'}
              options={[
                { value: 'satin', label: 'Satin' },
                { value: 'zigzag', label: 'Zigzag' },
                { value: 'e', label: 'E stitch' },
                { value: 'v', label: 'V stitch' },
                { value: 'none', label: 'None (raw edge)' },
              ]}
              onChange={(v) => s.setParams(ids, { coverStyle: v })}
            />
            <label htmlFor="appstops" className="prop-label">
              Stops
            </label>
            <Select<NonNullable<StitchObject['params']['applStops']>>
              id="appstops"
              value={o.params.applStops ?? 'both'}
              options={[
                { value: 'both', label: 'Place, then trim (2 stops)' },
                { value: 'precut', label: 'Pre-cut piece (1 stop)' },
                { value: 'trim', label: 'Fabric laid first, trim (1 stop)' },
                { value: 'none', label: 'No stops' },
              ]}
              onChange={(v) => s.setParams(ids, { applStops: v === 'both' ? undefined : v })}
            />
            <label htmlFor="appfabric" className="prop-label">
              Fabric color
            </label>
            <span className="appl-fabric">
              <input id="appfabric" type="color" aria-label="Appliqué fabric color" value={o.params.fabricColor ?? '#e8dcc8'} onChange={(e) => s.setParams(ids, { fabricColor: e.target.value.toUpperCase() }, 'fabricColor')} />
              {o.params.fabricColor && (
                <button className="link-btn small-link" onClick={() => s.setParams(ids, { fabricColor: undefined })}>
                  Clear
                </button>
              )}
            </span>
          </div>
        )}
        {o.type === 'applique' && (
          <div className="prop-line">
            <label className="prop-label" htmlFor="partial" title="Where shapes sewn later lie over the edge, it is left uncovered">
              Leave edges under later shapes
            </label>
            <Switch id="partial" label="Leave edges under later shapes uncovered" checked={!!o.params.partialCover} onChange={(v) => s.setParams(ids, { partialCover: v || undefined })} />
          </div>
        )}
        {o.type === 'applique' && (
          <div className="cut-row" role="group" aria-label="Cut file">
            <span className="prop-label">
              <Icon name="download" small /> Cut file
            </span>
            {(['svg', 'dxf', 'plt'] as const).map((k) => (
              <button key={k} className="btn small" onClick={() => downloadCutFile([o], k)}>
                {k.toUpperCase()}
              </button>
            ))}
            <button className="btn small" title="The pieces at actual size, mirrored for tracing onto fusible web" onClick={() => downloadCutFile([o], 'pdf')}>
              Mirrored PDF
            </button>
          </div>
        )}
        {o.type === 'tatami' && r.fillPattern === 'rows' && (
          <>
            <div className="prop-grid two">
              <label htmlFor="texture" className="prop-label">
                Texture
              </label>
              <Select<FillTexture>
                id="texture"
                value={r.texture}
                options={[
                  { value: 'none', label: 'None (brick)' },
                  { value: 'zigzag', label: 'Zigzag' },
                  { value: 'swell', label: 'Swell' },
                  { value: 'steps', label: 'Steps' },
                  { value: 'herringbone', label: 'Herringbone' },
                  { value: 'diamond', label: 'Embossed diamonds' },
                  { value: 'basket', label: 'Embossed basket weave' },
                  { value: 'scales', label: 'Embossed scales' },
                ]}
                onChange={(v) => s.setParams(ids, { texture: v })}
              />
            </div>
            {r.texture !== 'none' && (
              <div className="prop-grid">
                <LenRow label="Texture size" name="Texture size" value={r.textureSize} min={40} max={400} step={5} units={units} onChange={(v) => s.setParams(ids, { textureSize: v }, 'textureSize')} />
              </div>
            )}
            {r.texture === 'none' && (
              <div className="prop-line">
                <label className="prop-label" htmlFor="rshift">
                  Random shift
                </label>
                <Switch id="rshift" label="Random shift" checked={r.randomShift} onChange={(v) => s.setParams(ids, { randomShift: v })} />
              </div>
            )}
            <div className="prop-line">
              <label className="prop-label" htmlFor="fade">
                Fade
              </label>
              <Switch id="fade" label="Fade" checked={r.fadeTo > 0} onChange={(v) => s.setParams(ids, { fadeTo: v ? Math.max(30, r.rowSpacing * 6) : 0 })} />
              {r.fadeTo > 0 && (
                <button className="toggle-chip" aria-pressed={r.fadeReverse} title="Fade the other way" onClick={() => s.setParams(ids, { fadeReverse: !r.fadeReverse })}>
                  Reverse
                </button>
              )}
            </div>
            {r.fadeTo > 0 && (
              <div className="prop-grid">
                <LenRow label="Fades to" name="Fade spacing" value={r.fadeTo} min={Math.max(6, r.rowSpacing + 2)} max={80} step={1} units={units} onChange={(v) => s.setParams(ids, { fadeTo: v }, 'fadeTo')} />
                <p className="prop-hint">The rows spread out across the shape. Turn the angle to point the fade.</p>
              </div>
            )}
            {r.fillPattern === 'rows' && (
              <button className="btn small block" title="This fill fades out while a copy in a second color fades in on top" onClick={() => s.addColourBlend(o.id)}>
                Blend into another color
              </button>
            )}
          </>
        )}
        {o.type === 'satin' && closed && o.geometry.kind !== 'satin' && (
          <div className="prop-line">
            <label className="prop-label" htmlFor="strokes">
              Follow strokes
            </label>
            <Switch id="strokes" label="Follow strokes" checked={!!o.params.strokeSatin} onChange={(v) => s.setParams(ids, { strokeSatin: v })} />
          </div>
        )}
        {o.type === 'satin' && (o.geometry.kind === 'satin' || o.geometry.kind === 'polyline') && !r.puff && (
          <div className="prop-grid two">
            <label htmlFor="satinstyle" className="prop-label">
              Satin style
            </label>
            <Select<SatinStyle>
              id="satinstyle"
              value={r.satinStyle}
              onChange={(v) => s.setParams(ids, { satinStyle: v === 'plain' ? undefined : v })}
              options={[
                { value: 'plain', label: 'Plain' },
                { value: 'zigzag', label: 'Open zigzag' },
                { value: 's', label: 'S-stitch (rope)' },
                { value: 'swirl', label: 'Swirl' },
                { value: 'fur', label: 'Fur (ragged edge)' },
                { value: 'merrow', label: 'Merrow (patch edge)' },
              ]}
            />
          </div>
        )}
        {o.type === 'satin' && (
          <>
            {(o.geometry.kind === 'satin' || o.geometry.kind === 'polyline') && !r.puff && r.satinStyle === 'plain' && (
              <div className="prop-line">
                <label className="prop-label" htmlFor="autosp">
                  Auto spacing
                </label>
                <Switch id="autosp" label="Spacing follows the width" checked={r.autoSpacing} onChange={(v) => s.setParams(ids, { autoSpacing: v || undefined })} />
              </div>
            )}
            <div className="prop-line">
              <label className="prop-label" htmlFor="shortst">
                Short stitches on curves
              </label>
              <Switch id="shortst" label="Short stitches on curves" checked={r.shortStitches} onChange={(v) => s.setParams(ids, { shortStitches: v })} />
            </div>
            <div className="prop-line">
              <label className="prop-label" htmlFor="puff">
                3D puff (foam)
              </label>
              <Switch id="puff" label="3D puff (foam)" checked={r.puff} onChange={(v) => s.setParams(ids, { puff: v || undefined, shortStitches: undefined })} />
            </div>
            {r.puff && <p className="meta prop-note">Dense satin, no underlay, with closed ends that cut the foam. Give puffed parts their own thread color so the machine stops for you to lay the foam.</p>}
            <div className="prop-line">
              <span className="prop-label">Split satin wider than</span>
              <div className="num-fixed">
                <NumberInput
                  label="Split satin wider than"
                  value={toDisplay(r.splitAbove, units)}
                  unit={units}
                  decimals={units === 'mm' ? 1 : 2}
                  min={toDisplay(30, units)}
                  max={toDisplay(150, units)}
                  onChange={(v) => s.setParams(ids, { splitAbove: fromDisplay(v, units) })}
                />
              </div>
            </div>
          </>
        )}
        {closed && <ShadowTool ids={[o.id]} />}
        <button className="disclosure" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}>
          <Icon name={advanced ? 'chevron-down' : 'chevron-right'} small />
          <span>
            <span className="d-title">Advanced</span>
            {!advanced && <span className="d-sub">Underlay, pull compensation, ties</span>}
          </span>
        </button>
        {advanced && <AdvancedSection o={o} />}
      </fieldset>
    </section>
  );
}

/** Settings of cut lines. A cut has one object for each needle, so they change together. */
function CutOptions({ objects }: { objects: StitchObject[] }) {
  const project = useEditor((s) => s.project)!;
  const s = useEditor.getState();
  const units = project.units;
  const r = resolveParams(objects[0], project.fabricPreset);
  const groups = new Set(objects.map((o) => o.group));
  const ids = project.objects.filter((o) => isCut(o) && (objects.includes(o) || (o.group && groups.has(o.group)))).map((o) => o.id);
  return (
    <>
      <div className="prop-grid">
        <ParamRow label="Bridges" value={r.cutBridges} min={0} max={12} step={1} unit="×" decimals={0} numLabel="Bridges in each cut" onChange={(v) => s.setParams(ids, { cutBridges: Math.round(v) }, 'cutBridges')} />
        {r.cutBridges > 0 && <LenRow label="Bridge width" name="Bridge width" value={r.cutBridge} min={5} max={50} step={1} units={units} onChange={(v) => s.setParams(ids, { cutBridge: v }, 'cutBridge')} />}
      </div>
      <p className="meta prop-note">
        For cutwork needles, not thread. The machine stops at each cutting color: put in the needle with that number. Bridges hold the piece in place until you snip them. Turn the design here, not on the machine, or the needles no longer match. Sew a satin edge after the cut to finish the hole.
      </p>
    </>
  );
}

/** Parts made editable from a stitch file sew their original stitches until they are changed. */
function KeptNote({ o, readOnly }: { o: StitchObject; readOnly: boolean }) {
  if (usesKeptStitches(o)) {
    return <p className="prop-hint kept-note">Sewn with its original stitches. Moving or turning keeps them; a new shape, size or stitch setting restitches it here.</p>;
  }
  const k = o.kept!;
  const restore = () =>
    useEditor.getState().update(
      (p) => ({
        ...p,
        objects: p.objects.map((x) => (x.id === o.id ? { ...x, type: k.type, geometry: k.geometry, params: k.params, advanced: k.advanced ?? x.advanced } : x)),
      }),
      { dirty: [o.id] },
    );
  return (
    <p className="prop-hint kept-note">
      Restitched here after your changes.{' '}
      {!readOnly && !o.locked && (
        <button className="btn small" onClick={restore}>
          Put back the original stitches
        </button>
      )}
    </p>
  );
}

function AdvancedSection({ o }: { o: StitchObject }) {
  const project = useEditor((s) => s.project)!;
  const s = useEditor.getState();
  const ids = [o.id];
  const r = resolveParams(o, project.fabricPreset);
  const units = project.units;
  const [satinW, setSatinW] = useState(30);
  const [cornerR, setCornerR] = useState(20);
  const underlayValue = o.advanced.underlay ?? 'inherit';
  const inherited = UNDERLAY_OPTIONS.find((u) => u.id === resolveParams({ ...o, advanced: { ...o.advanced, underlay: 'inherit' } }, project.fabricPreset).underlay)?.name;
  const closed = areasOf(o.geometry).length > 0;
  return (
    <div className="advanced">
      {o.type === 'satin' && o.geometry.kind === 'polyline' && o.geometry.points.length >= 3 && (
        <div className="prop-grid two">
          <label htmlFor="satincorners" className="prop-label">
            Corners
          </label>
          <Select<'mitre' | 'lap'>
            id="satincorners"
            value={o.params.satinCorners ?? 'mitre'}
            onChange={(v) => s.setParams(ids, { satinCorners: v === 'mitre' ? undefined : v })}
            options={[
              { value: 'mitre', label: 'Turn the corner (mitre)' },
              { value: 'lap', label: 'Lap over (square corners)' },
            ]}
          />
        </div>
      )}
      {o.type === 'satin' && (o.geometry.kind === 'satin' || o.geometry.kind === 'polyline') && !r.puff && r.satinStyle !== 'zigzag' && (
        <div className="prop-grid">
          <LenRow
            label="End spacing"
            name="Satin spacing at the end (changes evenly along the column)"
            value={r.densityEnd || r.density}
            min={2}
            max={20}
            step={0.5}
            units={units}
            onChange={(v) => s.setParams(ids, { densityEnd: Math.abs(v - r.density) < 0.5 ? undefined : v }, 'densityEnd')}
          />
        </div>
      )}
      {o.type !== 'run' && (
        <div className="prop-grid two">
          <label htmlFor="und" className="prop-label">
            Underlay
          </label>
          <Select<'inherit' | UnderlayType>
            id="und"
            value={underlayValue}
            options={[{ value: 'inherit', label: `Preset (${inherited})` }, ...UNDERLAY_OPTIONS.map((u) => ({ value: u.id, label: u.name }))]}
            onChange={(v) => s.setAdvanced(ids, { underlay: v })}
          />
          <label htmlFor="und2" className="prop-label">
            Second underlay
          </label>
          <Select<UnderlayType>
            id="und2"
            value={o.advanced.underlay2 ?? 'none'}
            options={UNDERLAY_OPTIONS.map((u) => ({ value: u.id, label: u.id === 'none' ? 'None' : u.name }))}
            onChange={(v) => s.setAdvanced(ids, { underlay2: v === 'none' ? undefined : v })}
          />
        </div>
      )}
      {o.type !== 'run' && (
        <div className="prop-grid">
          <LenRow label="Pull comp." name="Pull compensation" value={r.pullComp} min={0} max={10} step={0.5} units={units} onChange={(v) => s.setAdvanced(ids, { pullComp: v }, 'pullComp')} />
        </div>
      )}
      {o.type !== 'run' && o.advanced.pullComp !== undefined && o.advanced.pullComp !== 'inherit' && (
        <button className="link-btn small-link" onClick={() => s.setAdvanced(ids, { pullComp: 'inherit' })}>
          Use the preset's pull compensation
        </button>
      )}
      <div className="chips-row">
        {(
          [
            ['tieIn', 'Tie-in'],
            ['tieOff', 'Tie-off'],
            ['trimBefore', 'Trim before'],
            ['trimAfter', 'Trim after'],
            ['stopBefore', 'Stop before'],
          ] as const
        ).map(([k, label]) => (
          <button key={k} className="toggle-chip" aria-pressed={!!r[k]} onClick={() => s.setAdvanced(ids, { [k]: !r[k] })}>
            {label}
          </button>
        ))}
      </div>
      <div className="prop-grid">
        <LenRow
          label="Shortest stitch"
          name="Shortest stitch (shorter ones merge into the next)"
          value={o.advanced.minStitch ?? 0}
          min={0}
          max={20}
          step={1}
          units={units}
          onChange={(v) => s.setAdvanced(ids, { minStitch: v > 0 ? v : undefined }, 'minStitch')}
        />
      </div>
      {o.type === 'run' && (
        <div className="prop-grid two">
          <label htmlFor="pathrep" className="prop-label">
            Sew the line
          </label>
          <Select<'none' | 'backtrack' | 'repeat'>
            id="pathrep"
            value={o.params.pathRepeat ?? 'none'}
            onChange={(v) => s.setParams(ids, { pathRepeat: v === 'none' ? undefined : v })}
            options={[
              { value: 'none', label: 'Once' },
              { value: 'backtrack', label: 'There and back' },
              { value: 'repeat', label: 'There, back and there' },
            ]}
          />
        </div>
      )}
      <SewPointRow o={o} which="entry" label="Entry point" />
      <SewPointRow o={o} which="exit" label="Exit point" />
      <SavedStylesRow o={o} />
      <div className="adv-actions">
        {o.type === 'run' && o.geometry.kind !== 'stitches' && (
          <div className="prop-line">
            <span className="prop-label">Convert to satin</span>
            <div className="num-fixed">
              <NumberInput label="Satin width" value={toDisplay(satinW, units)} unit={units} decimals={1} min={toDisplay(10, units)} max={toDisplay(100, units)} onChange={(v) => setSatinW(fromDisplay(v, units))} />
            </div>
            <button className="btn small" onClick={() => s.convertToSatin(ids, satinW)}>
              Convert
            </button>
          </div>
        )}
        {o.type === 'run' && !o.locked && pathsOf(o.geometry).length > 1 && (
          <button className="btn small" title="All its lines in one continuous run, each line sewn out and back: no jumps or trims" onClick={() => s.redwork([o.id])}>
            Sew in one pass (redwork)
          </button>
        )}
        {closed && (
          <button className="btn small" onClick={() => s.offsetOutline(o.id, 5)}>
            Add outline (run, 0.5 mm outside)
          </button>
        )}
        {hasHoles(o.geometry) && (
          <button className="btn small" onClick={() => s.fillHolesIn(ids)}>
            Fill in the holes
          </button>
        )}
        {!o.text && (o.geometry.kind === 'polygon' || o.geometry.kind === 'polyline' || o.geometry.kind === 'compound') && (
          <div className="prop-line convert-row">
            <span className="prop-label">Round the corners</span>
            <div className="num-fixed">
              <NumberInput label="Corner radius" value={toDisplay(cornerR, units)} unit={units} decimals={1} min={toDisplay(5, units)} max={toDisplay(200, units)} onChange={(v) => setCornerR(fromDisplay(v, units))} />
            </div>
            <button className="btn small" title="Every corner becomes round. To round one corner, double-click its point with Node edit." onClick={() => s.roundCornersOf(ids, cornerR)}>
              Round
            </button>
          </div>
        )}
        {closed && !o.text && (
          <button className="btn small" onClick={() => s.regionToLine(o.id, 30)}>
            Region to line (spiral)
          </button>
        )}
      </div>
    </div>
  );
}

/** Saved styles: apply one, or save this object's settings under a name (kept in this browser). */
function SavedStylesRow({ o }: { o: StitchObject }) {
  const [styles, setStyles] = useState<SavedStyle[]>(loadStyles);
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const s = useEditor.getState();
  const save = () => {
    if (!name.trim()) return;
    setStyles(saveStyle({ name, type: o.type, params: o.params, advanced: o.advanced }));
    toast(`Saved the style “${name.trim()}”.`);
    setNaming(false);
    setName('');
  };
  return (
    <div className="saved-styles">
      <div className="prop-grid two">
        <label htmlFor="savedstyle" className="prop-label">
          Saved style
        </label>
        <div className="select-with-btn">
          <Select
            id="savedstyle"
            value=""
            onChange={(v) => {
              const st = styles.find((x) => x.name === v);
              if (st) {
                s.applySavedStyle([o.id], st);
                toast(`Applied the style “${st.name}”.`);
              }
            }}
            options={[{ value: '', label: styles.length ? 'Apply a saved style…' : 'No saved styles yet' }, ...styles.map((x) => ({ value: x.name, label: x.name }))]}
          />
          <IconButton icon="save" size="xs" label="Save these settings as a style" onClick={() => setNaming(!naming)} />
        </div>
      </div>
      {naming && (
        <div className="style-name">
          <input
            className="input"
            aria-label="Style name"
            placeholder="Name, e.g. Cap satin"
            maxLength={40}
            value={name}
            autoFocus
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => {
              e.stopPropagation();
              if (e.key === 'Enter') save();
              if (e.key === 'Escape') setNaming(false);
            }}
          />
          <button className="btn small" onClick={save} disabled={!name.trim()}>
            Save style
          </button>
          {styles.some((x) => x.name.toLowerCase() === name.trim().toLowerCase()) && <span className="meta">Replaces the saved one</span>}
        </div>
      )}
    </div>
  );
}

function SewPointRow({ o, which, label }: { o: StitchObject; which: 'entry' | 'exit'; label: string }) {
  const picking = useEditor((st) => st.pickPoint?.id === o.id && st.pickPoint.which === which);
  const units = useEditor((st) => st.project!.units);
  const s = useEditor.getState();
  const pt = o[which];
  return (
    <div className="prop-line">
      <span className="prop-label">{label}</span>
      <span className="meta mono sew-pt">{pt ? `${fmtLen(pt[0], units)}, ${fmtLen(pt[1], units)}` : 'Auto'}</span>
      <div className="bool-btns">
        <button className={`btn small${picking ? ' pressed' : ''}`} aria-pressed={picking} onClick={() => s.setPickPoint(picking ? null : { id: o.id, which })}>
          {picking ? 'Click the canvas…' : 'Set'}
        </button>
        {pt && (
          <button className="btn small" onClick={() => s.setSewPoint(o.id, which, null)}>
            Clear
          </button>
        )}
      </div>
    </div>
  );
}

function ThreadRow({ ids, value }: { ids: string[]; value: string | null }) {
  const threads = useEditor((st) => st.project!.threads);
  return (
    <div className="prop-grid two">
      <span className="prop-label">Thread</span>
      <ThreadPicker threads={threads} value={value} onChange={(v) => useEditor.getState().setObjectThread(ids, v)} />
    </div>
  );
}

function MultiSelection({ objects, readOnly }: { objects: StitchObject[]; readOnly: boolean }) {
  const project = useEditor((s) => s.project)!;
  const plan = useEditor((s) => s.plan);
  const s = useEditor.getState();
  const units = project.units;
  const b = objectsBounds(objects);
  // Prefer stitched extents (includes pull compensation and satin width).
  let w = b ? b.maxX - b.minX : 0;
  let h = b ? b.maxY - b.minY : 0;
  if (plan) {
    const idx = new Set(objects.map((o) => o.id));
    let sb: { minX: number; minY: number; maxX: number; maxY: number } | null = null;
    for (const st of plan.objectStats) {
      if (!idx.has(st.id) || !st.bounds) continue;
      sb = sb
        ? { minX: Math.min(sb.minX, st.bounds.minX), minY: Math.min(sb.minY, st.bounds.minY), maxX: Math.max(sb.maxX, st.bounds.maxX), maxY: Math.max(sb.maxY, st.bounds.maxY) }
        : { ...st.bounds };
    }
    if (sb) {
      w = sb.maxX - sb.minX;
      h = sb.maxY - sb.minY;
    }
  }
  const tooWide = w > project.hoop.width;
  const tooTall = h > project.hoop.height;
  const closedCount = objects.filter((o) => areasOf(o.geometry).length > 0 && o.type !== 'stitches').length;
  const editable = !readOnly && objects.every((o) => !o.locked);
  const allTypes = Array.from(new Set(objects.map((o) => o.type)));
  const angles = new Set(objects.map((o) => resolveParams(o, project.fabricPreset).angleDeg));
  const sharedAngle = angles.size === 1 ? [...angles][0] : null;
  // A fill and a line selected together: the line can steer the fill's rows.
  const guidePair = (() => {
    if (objects.length !== 2) return null;
    const fill = objects.find((o) => !o.text && o.type === 'tatami' && areasOf(o.geometry).length > 0 && (o.params.fillPattern ?? 'rows') === 'rows');
    const line = objects.find((o) => o !== fill && o.geometry.kind === 'polyline');
    return fill && line ? { fill, line } : null;
  })();
  // A fill or run and a line selected together: the line can become their motif.
  const motifPair = (() => {
    if (objects.length !== 2) return null;
    const line = objects.find((o) => o.geometry.kind === 'polyline' && !o.text);
    const target = objects.find((o) => o !== line && !o.text && ((o.type === 'run' && o.geometry.kind !== 'polyline') || (o.type === 'tatami' && areasOf(o.geometry).length > 0)));
    return line && target ? { target, line } : null;
  })();
  // Lettering and a line selected together: the text can run along the line.
  const textPair = (() => {
    if (objects.length !== 2) return null;
    const text = objects.find((o) => o.text);
    const line = objects.find((o) => o !== text && o.geometry.kind === 'polyline');
    return text && line ? { text, line } : null;
  })();
  return (
    <section className="props" aria-labelledby="proph">
      <div className="panel-head inline">
        <h2 id="proph" className="label-caps">
          Selection
        </h2>
        <span className="meta">{objects.length} objects</span>
        {editable && <StyleButtons ids={objects.map((o) => o.id)} />}
      </div>
      <fieldset className="props-body" disabled={!editable}>
        {/* Exact width and height are in Arrange, under Size and position. */}
        {(tooWide || tooTall) && (
          <button className="btn pri block tall-btn" onClick={() => s.scaleToFitHoop()}>
            Scale to fit hoop ({fmtLen(tooWide ? project.hoop.width : project.hoop.height, units)} {units})
          </button>
        )}
        {guidePair && (
          <button className="btn block" title="The fill's rows bend to follow the line; the line itself is used up" onClick={() => s.guideFillByLine(guidePair.fill.id, guidePair.line.id)}>
            Curve the fill along the line
          </button>
        )}
        {motifPair && (
          <button
            className="btn block"
            title="The line becomes one repeat of a motif pattern for the other object; the line itself is used up"
            onClick={() => s.motifFromLine(motifPair.target.id, motifPair.line.id)}
          >
            Use the line as the motif
          </button>
        )}
        {guidePair && (
          <button
            className="btn block"
            title="Every row of the fill puts a needle point on the line, so it shows as a groove carved into the fill; the line itself is used up"
            onClick={() => s.carveFillByLine(guidePair.fill.id, guidePair.line.id)}
          >
            Carve the line into the fill
          </button>
        )}
        {objects.length >= 2 && new Set(objects.map((o) => o.thread)).size === 1 && objects.some((o) => o.type !== 'run') && (
          objects.every((o) => o.branch && o.branch === objects[0].branch) ? (
            <button className="btn block" title="Trims and jumps between these objects come back" onClick={() => s.unbranch(objects.map((o) => o.id))}>
              Unbranch
            </button>
          ) : (
            <button
              className="btn block"
              title="Branching: from one object to the next, the thread travels in stitches hidden under the objects still to come, instead of a jump and a trim"
              onClick={() => s.branchSelected(objects.map((o) => o.id))}
            >
              Branch them (fewer trims)
            </button>
          )
        )}
        {objects.every((o) => o.type === 'run' && !o.locked && !isCut(o)) && (
          <button className="btn block" title="The lines become one continuous run, each line sewn out and back: no jumps or trims" onClick={() => s.redwork(objects.map((o) => o.id))}>
            Sew the lines in one pass (redwork)
          </button>
        )}
        {objects.every(isCut) && <CutOptions objects={objects} />}
        {textPair && (
          <button className="btn block" title="The letters stand on the line; the line itself is used up" onClick={() => void putTextOnLine(textPair.text.id, textPair.line.id)}>
            Put the text on the line
          </button>
        )}
        {allTypes.length === 1 && allTypes[0] !== 'stitches' && (
          <SegmentedControl<StitchType>
            label="Stitch type"
            grid
            value={allTypes[0]}
            options={[
              { value: 'run', label: 'Run' },
              { value: 'satin', label: 'Satin' },
              { value: 'tatami', label: 'Tatami', disabled: closedCount < objects.length },
              { value: 'contour', label: 'Contour', disabled: closedCount < objects.length },
              ...(closedCount === objects.length && !objects.some((o) => o.text) ? [{ value: 'applique' as StitchType, label: 'Appliqué' }] : []),
            ]}
            onChange={(t) => s.setObjectType(objects.map((o) => o.id), t)}
          />
        )}
        {allTypes.length > 1 && !allTypes.includes('stitches') && (
          <div className="prop-grid two">
            <span className="prop-label">Stitch type</span>
            <Select<StitchType | 'mixed'>
              label="Stitch type for all selected"
              value="mixed"
              options={[
                { value: 'mixed', label: 'Mixed' },
                { value: 'run', label: 'Run' },
                { value: 'satin', label: 'Satin' },
                ...(closedCount === objects.length
                  ? ([
                      { value: 'tatami', label: 'Tatami' },
                      { value: 'contour', label: 'Contour' },
                    ] as { value: StitchType; label: string }[])
                  : []),
              ]}
              onChange={(t) => t !== 'mixed' && s.setObjectType(objects.map((o) => o.id), t)}
            />
          </div>
        )}
        <ThreadRow ids={objects.map((o) => o.id)} value={objects.every((o) => o.thread === objects[0].thread) ? objects[0].thread : null} />
        {objects.every((o) => o.type === 'satin') && (
          <>
            <div className="prop-line">
              <label className="prop-label" htmlFor="puff-all">
                3D puff (foam)
              </label>
              <Switch
                id="puff-all"
                label="3D puff (foam) for all selected"
                checked={objects.every((o) => !!o.params.puff)}
                onChange={(v) => s.setParams(objects.map((o) => o.id), { puff: v || undefined, shortStitches: undefined })}
              />
            </div>
            {objects.some((o) => o.params.puff) && <p className="meta prop-note">Give puffed parts their own thread color so the machine stops for you to lay the foam.</p>}
          </>
        )}
        {objects.every((o) => o.type === 'tatami' && ANGLED_PATTERNS.includes(o.params.fillPattern ?? 'rows')) && (
          <div className="prop-grid">
            <ParamRow
              label="Angle"
              value={sharedAngle ?? resolveParams(objects[0], project.fabricPreset).angleDeg}
              min={0}
              max={180}
              step={1}
              unit="°"
              decimals={0}
              numLabel={sharedAngle === null ? 'Angle in degrees (mixed)' : 'Angle in degrees'}
              onChange={(v) => s.setParams(objects.map((o) => o.id), { angleDeg: Math.round(v) }, 'angle')}
            />
          </div>
        )}
        {closedCount >= 2 && (
          <div className="bool-row">
            <span className="prop-label">Combine shapes</span>
            <div className="bool-btns">
              <button className="btn small" onClick={() => s.booleanSelected('union')}>
                Union
              </button>
              <button className="btn small" onClick={() => s.booleanSelected('difference')} title="Cut the other shapes out of the first one in sewing order">
                Subtract
              </button>
              <button className="btn small" onClick={() => s.booleanSelected('intersection')}>
                Intersect
              </button>
            </div>
          </div>
        )}
        {closedCount >= 1 && <ShadowTool ids={objects.filter((o) => areasOf(o.geometry).length > 0).map((o) => o.id)} />}
        <div className="bool-row">
          <div className="bool-btns">
            <button className="btn small" onClick={() => s.duplicateSelected()}>
              Duplicate
            </button>
            <button className="btn small" onClick={() => s.deleteSelected()}>
              Delete
            </button>
          </div>
        </div>
      </fieldset>
    </section>
  );
}

/** Global settings for the whole design (never repeated per object). */
export function DesignSection() {
  const project = useEditor((s) => s.project)!;
  const grid = useEditor((s) => s.grid);
  const s = useEditor.getState();
  const hoopValue = [...HOOPS, ...LONG_HOOPS].some((h) => h.id === project.hoop.id) ? project.hoop.id : 'custom';
  return (
    <section className="props design-section" aria-labelledby="designh">
      <div className="panel-head inline">
        <h2 id="designh" className="label-caps">
          Design
        </h2>
      </div>
      <div className="props-body">
        <div className="prop-grid two">
          <label htmlFor="mach" className="prop-label">
            Machine
          </label>
          <Select
            id="mach"
            value={project.machine.brand}
            options={MACHINES.map((m) => ({ value: m.id, label: m.name }))}
            onChange={(v) => s.setProjectFields({ machine: { brand: v, defaultFormat: MACHINES.find((m) => m.id === v)?.format ?? null } })}
          />
          <label htmlFor="hoop" className="prop-label">
            Hoop
          </label>
          <Select
            id="hoop"
            value={hoopValue}
            options={[
              ...HOOPS.map((h) => ({ value: h.id, label: h.cap ? `${h.label} ${hoopLabel(h)} mm` : `${hoopLabel(h)} mm` })),
              ...LONG_HOOPS.map((h) => ({ value: h.id, label: `${hoopLabel(h)} mm, ${h.positions} positions` })),
              ...(hoopValue === 'custom' ? [{ value: 'custom', label: `${hoopLabel(project.hoop)} mm (custom)` }] : []),
            ]}
            onChange={(v) => {
              const h = [...HOOPS, ...LONG_HOOPS].find((x) => x.id === v);
              if (h) s.setProjectFields({ hoop: { id: h.id, width: h.width, height: h.height }, hoopTurned: undefined });
            }}
          />
          <span />
          <button
            type="button"
            className={`toggle-chip hoop-turn${project.hoopTurned ? ' on' : ''}`}
            aria-pressed={!!project.hoopTurned}
            title="For a wide design: the hoop turns a quarter on screen, and the machine file is turned back so it sews in the hoop as the machine holds it. Hoop the garment sideways."
            onClick={() => s.setProjectFields({ hoop: { ...project.hoop, width: project.hoop.height, height: project.hoop.width }, hoopTurned: !project.hoopTurned || undefined })}
          >
            {project.hoopTurned ? 'Hoop turned 90° (turn back)' : 'Turn the hoop 90°'}
          </button>
          <label htmlFor="fabric" className="prop-label">
            Fabric
          </label>
          <Select id="fabric" value={project.fabricPreset} options={FABRICS.map((f) => ({ value: f.id, label: f.name }))} onChange={(v) => s.setProjectFields({ fabricPreset: v })} />
          <FabricAdviceCard fabric={project.fabricPreset} />
          <span className="prop-label">Units</span>
          <SegmentedControl
            label="Units"
            grid
            tall
            value={project.units}
            onChange={(u) => s.setProjectFields({ units: u })}
            options={[
              { value: 'mm', label: 'mm' },
              { value: 'in', label: 'in' },
            ]}
          />
          <label htmlFor="spm" className="prop-label">
            Speed
          </label>
          <NumberInput id="spm" label="Machine speed in stitches per minute" value={project.spm ?? 800} decimals={0} min={100} max={1500} unit="spm" onChange={(v) => s.setProjectFields({ spm: Math.round(v) })} />
          <label htmlFor="hidden" className="prop-label">
            Hidden stitches
          </label>
          <div className="grid-row">
            <Switch id="hidden" label="Remove hidden stitches" checked={!!project.removeHidden} onChange={(v) => s.setProjectFields({ removeHidden: v })} />
          </div>
          <label htmlFor="basting" className="prop-label">
            Basting
          </label>
          <div className="grid-row">
            <Switch
              id="basting"
              label="Sew a basting box around the design first"
              checked={!!project.basting}
              onChange={(v) => s.setProjectFields({ basting: v })}
            />
          </div>
          <label htmlFor="trimabove" className="prop-label">
            Trims
          </label>
          <NumberInput
            id="trimabove"
            label="Cut the thread on jumps longer than"
            value={toDisplay(project.trimAbove ?? TRIM_ABOVE, project.units)}
            decimals={project.units === 'mm' ? 1 : 2}
            min={toDisplay(TRAVEL_STITCH_MAX, project.units)}
            max={toDisplay(200, project.units)}
            unit={project.units}
            onChange={(v) => {
              const t = fromDisplay(v, project.units);
              s.setProjectFields({ trimAbove: t === TRIM_ABOVE ? undefined : t });
            }}
          />
          <label htmlFor="gridsize" className="prop-label">
            Grid
          </label>
          <div className="grid-row">
            <Switch label="Show grid" checked={grid.show} onChange={(v) => s.setGrid({ show: v })} />
            <Select
              id="gridsize"
              label="Grid size"
              value={String(grid.size)}
              options={gridSizes(project.units).map((g) => ({ value: String(g.value), label: g.label }))}
              onChange={(v) => s.setGrid({ size: Number(v) })}
            />
          </div>
          <label htmlFor="underneath" className="prop-label">
            Underlay
          </label>
          <div className="grid-row">
            <Switch id="underneath" label="Show stitches underneath in Realistic" checked={grid.underneath} onChange={(v) => s.setGrid({ underneath: v })} />
          </div>
          <span className="prop-label">Snap</span>
          <div className="chips-row">
            <button className="toggle-chip" aria-pressed={grid.snap} onClick={() => s.setGrid({ snap: !grid.snap })}>
              Grid
            </button>
            <button className="toggle-chip" aria-pressed={grid.smart} onClick={() => s.setGrid({ smart: !grid.smart })}>
              Objects &amp; hoop
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
