import { roundCorners } from '../model/nodes';
import { motifFromLine } from '../engine/motifs';
import { create } from 'zustand';
import { envelopeObject, fillHoles, globeObject, slantObject } from '../model/envelope';
import { asCopied, type SavedStyle } from '../model/savedStyles';
import { alignObjects, backgroundObject, circleCopies, distributeObjects, echoObject, flipObject, gridCopies, mirrorCopies, patchEdge, regionToLines, type AlignTo, type BackgroundKind, type FlipAxis, type MirrorKind } from '../model/arrange';
import { booleanAreas, offsetAreas, type BoolOp } from '../engine/clip';
import { knifeObject, knifeTouches } from '../model/knife';
import { shadowOf, type ShadowDirection } from '../model/shadow';
import { laydownObject } from '../model/laydown';
import { cutworkObjects } from '../model/cutwork';
import { nearestSwatch } from '../presets/threadPalettes';
import { areasOf, unionBounds, type Area } from '../engine/geom';
import type { Warning } from '../engine/warnings';
import { stitchesToObjects } from '../importers/stitchToObjects';
import { ensureThread, newId, soloHiddenIds } from '../model/project';
import { copyStyle, pasteStyle, type CopiedStyle } from '../model/style';
import { colourBlend } from '../model/blend';
import { redworkObjects } from '../model/redwork';
import { closeShape, objectsBounds, rotateObject, runToSatin, scaleObject, setSatinWidth, translateObject } from '../model/transform';
import type {
  AdvancedParams,
  Backdrop,
  ObjectParams,
  Project,
  Pt,
  StitchObject,
  StitchPlan,
  StitchType,
  Thread,
  ThreadChart,
  TextWarp,
} from '../model/types';

export type ViewMode = 'artwork' | 'objects' | 'stitches' | 'realistic';
export type ToolId =
  | 'select'
  | 'node'
  | 'pen'
  | 'run'
  | 'satin'
  | 'fill'
  | 'shapes'
  | 'lettering'
  | 'applique'
  | 'auto-digitize'
  | 'measure'
  | 'knife';

export interface SimState {
  active: boolean;
  playing: boolean;
  /** Commands sewn so far (index into the plan). */
  position: number;
  speed: number;
}

export interface GridPrefs {
  show: boolean;
  /** Grid size in 0.1 mm. */
  size: number;
  /** Snap moves, resizes and drawn points to the grid. */
  snap: boolean;
  /** Snap to other objects' edges and centers and to the hoop. */
  smart: boolean;
  /** Realistic view: also draw stitches that later stitching covers (underlay, travel). */
  underneath: boolean;
}

const PREFS_KEY = 'tatami.gridPrefs';
const DEFAULT_GRID: GridPrefs = { show: true, size: 50, snap: false, smart: true, underneath: false };

function loadGridPrefs(): GridPrefs {
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(PREFS_KEY) : null;
    if (raw) return { ...DEFAULT_GRID, ...(JSON.parse(raw) as Partial<GridPrefs>) };
  } catch {
    /* storage unavailable: use defaults */
  }
  return { ...DEFAULT_GRID };
}

export interface EditorState {
  project: Project | null;
  past: Project[];
  future: Project[];
  /** Coalesces rapid edits (slider drags) into one undo step. */
  lastEditKey: string | null;
  lastEditAt: number;
  selection: string[];
  view: ViewMode;
  tool: ToolId;
  /** Continue digitizing: the open line that new clicks add points to (Run tool). */
  continuing: string | null;
  /** Pixels per millimetre. 1 = 100%. */
  zoom: number;
  /** Screen offset (px) of the hoop center from the canvas center. */
  pan: { x: number; y: number };
  plan: StitchPlan | null;
  /** The project the current plan was computed from. */
  planFor: Project | null;
  warnings: Warning[];
  /** Thread used for newly drawn objects. */
  activeThread: string | null;
  computing: boolean;
  /** Ids edited since the last engine result (spinner in rows). */
  dirtyIds: string[];
  saveState: 'saved' | 'saving';
  sim: SimState;
  dialog: null | 'export' | 'auto-digitize' | 'lettering' | 'shortcuts' | 'library' | 'mockup' | 'density';
  /** Image the tracer opens with (a data URL), when it was opened from an import. */
  traceSource: string | null;
  warningsOpen: boolean;
  fitRequest: number;
  /** Waiting for a canvas click to set an object's entry or exit point. */
  pickPoint: { id: string; which: 'entry' | 'exit' } | null;
  grid: GridPrefs;
  /** Shapes tool: what a drag draws. */
  shapeKind: 'rect' | 'ellipse' | 'eyelet' | 'buttonhole' | 'knot';
  /** Fill tool: draw a shape, or click inside lines and shapes to fill that area. */
  fillMode: 'draw' | 'area';
  /** Lettering object whose text is being edited in place on the canvas. */
  editingTextId: string | null;
  /** View only: show just this colour block (counted from 0). Not saved, not undoable. */
  soloColor: number | null;
  /** Stitch settings on the "clipboard" (Copy stitch settings), for this session only. */
  copiedStyle: CopiedStyle | null;

  load(project: Project): void;
  update(fn: (p: Project) => Project, opts?: { key?: string; dirty?: string[] }): void;
  undo(): void;
  redo(): void;
  select(ids: string[], additive?: boolean): void;
  setView(v: ViewMode): void;
  setTool(t: ToolId): void;
  /** Pick up an open line where it ends and keep adding points to it. */
  continueLine(id: string): void;
  setZoom(z: number, pan?: { x: number; y: number }): void;
  setPan(p: { x: number; y: number }): void;
  requestFit(): void;
  setEngineResult(plan: StitchPlan, warnings: Warning[], forProject?: Project | null): void;
  setActiveThread(id: string | null): void;
  /** The thread new objects get: the active one, else the first, else a new navy thread. */
  ensureActiveThread(): string;
  setComputing(c: boolean): void;
  setSaveState(s: 'saved' | 'saving'): void;
  setDialog(d: EditorState['dialog']): void;
  /** Open the tracer, optionally with an image to trace. */
  openTracer(src?: string | null): void;
  setWarningsOpen(o: boolean): void;
  setSim(s: Partial<SimState>): void;
  setPickPoint(p: EditorState['pickPoint']): void;
  setEditingText(id: string | null): void;
  /** Show one colour block on its own, or everything again (null). */
  setSoloColor(block: number | null): void;
  /** Copy the stitch type and settings of one object. */
  copyStyleFrom(id: string): void;
  /** Paste copied stitch settings onto objects (one undo step). */
  pasteStyleTo(ids: string[]): void;
  /** Apply a saved style (model/savedStyles.ts) to objects. */
  applySavedStyle(ids: string[], style: SavedStyle): void;
  /** Lean the selected shapes sideways (lettering gets its own Slant setting). */
  slantSelected(deg: number): void;
  /** Bend the selected shapes inside an envelope (arch, bulge, wave…). */
  envelopeSelected(warp: TextWarp | 'globe', amount: number): void;
  /** Fill in the holes of shapes. */
  fillHolesIn(ids: string[]): void;
  /** A drawn line becomes the motif of a fill or a run (the line is used up). */
  motifFromLine(targetId: string, lineId: string): boolean;
  /** Join objects of one colour: travel runs under the next ones instead of trims. */
  branchSelected(ids: string[]): void;
  unbranch(ids: string[]): void;
  /** Round every corner of shapes and lines (radius 0.1 mm). */
  roundCornersOf(ids: string[], radius: number): void;
  /** Lettering becomes one object per letter (grouped), so parts can take other colours. */
  splitIntoLetters(id: string): number;
  setGrid(patch: Partial<GridPrefs>): void;
  setShapeKind(k: 'rect' | 'ellipse' | 'eyelet' | 'buttonhole' | 'knot'): void;
  setFillMode(m: 'draw' | 'area'): void;
  setSewPoint(id: string, which: 'entry' | 'exit', pt: Pt | null): void;

  // Document operations
  addObjects(objs: StitchObject[], threads?: Thread[]): void;
  deleteSelected(): void;
  duplicateSelected(): void;
  moveObject(from: number, to: number): void;
  toggleVisible(id: string): void;
  toggleLocked(id: string): void;
  renameObject(id: string, name: string): void;
  setObjectType(ids: string[], type: StitchType): void;
  setParams(ids: string[], params: Partial<ObjectParams>, key?: string): void;
  setAdvanced(ids: string[], adv: Partial<AdvancedParams>, key?: string): void;
  setObjectThread(ids: string[], threadId: string): void;
  setSatinWidth(ids: string[], width: number, key?: string): void;
  translateSelected(dx: number, dy: number, key?: string): void;
  scaleSelected(sx: number, sy: number, key?: string): void;
  rotateSelected(deg: number): void;
  flipSelected(axis: FlipAxis): void;
  alignSelected(to: AlignTo): void;
  distributeSelected(axis: 'horizontal' | 'vertical'): void;
  groupSelected(): void;
  ungroupSelected(): void;
  copyAroundCircle(count: number, radius: number): void;
  /** Mirror-merge copies of the selection (model/arrange.ts mirrorCopies). */
  mirrorSelected(kind: MirrorKind, gap: number, count?: number): void;
  /** Close open lines into shapes. */
  closeShapes(ids: string[]): void;
  /** Curved fill: the fill's rows follow the line, and the line itself is removed. */
  guideFillByLine(fillId: string, lineId: string): void;
  /** Carve a line into a fill: every row puts a needle point on it (the line is used up). */
  carveFillByLine(fillId: string, lineId: string): void;
  clearCarve(ids: string[]): void;
  /** Straight rows again (drop the guide line). */
  clearGuide(ids: string[]): void;
  /** Redwork: the selected run lines become one continuous run (per connected group). */
  redwork(ids: string[]): number;
  /** Colour blend: the fill fades out while a copy in another colour fades in on top. */
  addColourBlend(id: string): void;
  copyInGrid(rows: number, cols: number, gapX: number, gapY: number): void;
  addEcho(count: number, spacing: number): void;
  /** A merrow edge around the selection, sewn after it. */
  addPatchEdge(width: number): void;
  /** Cutwork: the selected shapes and lines become cut lines for four cutting needles. False when there is nothing to cut. */
  cutSelected(bridges: number): boolean;
  /** Ripple fill: where the rings close in (null = the shape's middle). */
  setRippleCenter(id: string, pt: Pt | null, key?: string): void;
  regionToLine(id: string, spacing: number): void;
  /** Turn raw stitches (opened stitch files) into editable objects. */
  makeEditable(): void;
  addBackground(kind: BackgroundKind, margin: number): void;
  scaleToFitHoop(): void;
  autoOrderByColor(): void;
  convertToSatin(ids: string[], width: number): void;
  booleanSelected(op: BoolOp): void;
  /**
   * Knife: cut along the line from a to b. Cuts the selected objects the line touches, or else
   * the topmost object it touches. Returns how many objects were cut (0 = nothing changed) and,
   * when nothing was cut, why.
   */
  knifeCut(a: Pt, b: Pt): { cut: number; reason?: 'missed' | 'stitches' | 'locked' | 'not-across' };
  offsetOutline(id: string, distance: number): void;
  /** Drop shadow behind the objects (model/shadow.ts): sewn before them, in `hex`. */
  addShadow(ids: string[], direction: ShadowDirection, distance: number, hex: string): void;
  /** Laydown (model/laydown.ts): an open mesh under the whole design, sewn first. Replaces an earlier one. Returns false when there is nothing to lay it under. */
  addLaydown(hex: string): boolean;
  replaceObject(obj: StitchObject, key?: string): void;
  /** Replace several objects at once (by id), e.g. the result of a drag. */
  replaceObjects(objs: StitchObject[], key?: string): void;
  addThread(hex: string, name?: string): string;
  /** Switch the design to another brand's chart, matching every thread to its closest colour there. */
  setThreadChart(chart: ThreadChart): number;
  updateThread(id: string, patch: Partial<Thread>): void;
  /** Remove a thread; objects using it switch to `replaceWith` (required when it is in use). */
  removeThread(id: string, replaceWith?: string): void;
  /** Cap sewing order: within each color block, center-out then bottom-up. */
  orderForCaps(): void;
  setProjectFields(patch: Partial<Project>, key?: string): void;
  setBackdrop(b: Backdrop | null): void;
  updateBackdrop(patch: Partial<Backdrop>, key?: string): void;
}

const HISTORY_LIMIT = 100;
const COALESCE_MS = 1200;

const editable = (o: StitchObject) => !o.locked;

export const useEditor = create<EditorState>((set, get) => {
  const mapSelected = (ids: string[], fn: (o: StitchObject) => StitchObject, key?: string) => {
    const idSet = new Set(ids);
    get().update(
      (p) => ({ ...p, objects: p.objects.map((o) => (idSet.has(o.id) && editable(o) ? fn(o) : o)) }),
      { key, dirty: ids },
    );
  };

  return {
    project: null,
    past: [],
    future: [],
    lastEditKey: null,
    lastEditAt: 0,
    selection: [],
    view: 'artwork',
    tool: 'select',
    continuing: null,
    zoom: 3,
    pan: { x: 0, y: 0 },
    plan: null,
    planFor: null,
    warnings: [],
    activeThread: null,
    computing: false,
    dirtyIds: [],
    saveState: 'saved',
    sim: { active: false, playing: false, position: 0, speed: 10 },
    dialog: null,
    traceSource: null,
    warningsOpen: false,
    fitRequest: 0,
    pickPoint: null,
    editingTextId: null,
    grid: loadGridPrefs(),
    shapeKind: 'rect',
    fillMode: 'draw',
    soloColor: null,
    copiedStyle: null,

    load(project) {
      set({
        project,
        past: [],
        future: [],
        selection: [],
        plan: null,
        planFor: null,
        warnings: [],
        activeThread: project.threads[0]?.id ?? null,
        dirtyIds: [],
        saveState: 'saved',
        lastEditKey: null,
        tool: 'select',
        continuing: null,
        view: 'artwork',
        sim: { active: false, playing: false, position: 0, speed: 10 },
        dialog: null,
        warningsOpen: false,
        fitRequest: get().fitRequest + 1,
        editingTextId: null,
        pickPoint: null,
        soloColor: null,
      });
    },

    update(fn, opts = {}) {
      const { project, past, lastEditKey, lastEditAt } = get();
      if (!project) return;
      const next = fn(project);
      if (next === project) return;
      const now = Date.now();
      const coalesce = !!opts.key && opts.key === lastEditKey && now - lastEditAt < COALESCE_MS;
      set({
        project: next,
        past: coalesce ? past : [...past, project].slice(-HISTORY_LIMIT),
        future: [],
        lastEditKey: opts.key ?? null,
        lastEditAt: now,
        dirtyIds: opts.dirty ? Array.from(new Set([...get().dirtyIds, ...opts.dirty])) : get().dirtyIds,
        saveState: 'saving',
      });
    },

    undo() {
      const { past, project, future } = get();
      if (!past.length || !project) return;
      const prev = past[past.length - 1];
      const ids = new Set(prev.objects.map((o) => o.id));
      set({
        project: prev,
        past: past.slice(0, -1),
        future: [project, ...future],
        lastEditKey: null,
        saveState: 'saving',
        selection: get().selection.filter((id) => ids.has(id)),
      });
    },

    redo() {
      const { past, project, future } = get();
      if (!future.length || !project) return;
      const next = future[0];
      const ids = new Set(next.objects.map((o) => o.id));
      set({
        project: next,
        past: [...past, project],
        future: future.slice(1),
        lastEditKey: null,
        saveState: 'saving',
        selection: get().selection.filter((id) => ids.has(id)),
      });
    },

    select(ids, additive = false) {
      if (!additive) return set({ selection: ids });
      const cur = new Set(get().selection);
      for (const id of ids) {
        if (cur.has(id)) cur.delete(id);
        else cur.add(id);
      }
      set({ selection: [...cur] });
    },

    setView: (view) => set({ view }),
    setSoloColor(block) {
      const p = get().project;
      const hidden = p ? soloHiddenIds(p, block) : null;
      set({ soloColor: hidden ? block : null, ...(hidden ? { selection: get().selection.filter((id) => !hidden.has(id)) } : {}) });
    },
    setTool: (tool) => set({ tool, continuing: null }),
    continueLine(id) {
      const o = get().project?.objects.find((x) => x.id === id);
      if (!o || o.locked || o.geometry.kind !== 'polyline') return;
      set({ tool: 'run', continuing: id, selection: [id] });
    },
    setZoom: (zoom, pan) => set({ zoom: Math.min(40, Math.max(0.25, zoom)), ...(pan ? { pan } : {}) }),
    setPan: (pan) => set({ pan }),
    requestFit: () => set({ fitRequest: get().fitRequest + 1 }),
    setEngineResult: (plan, warnings, forProject = get().project) =>
      set({ plan, warnings, planFor: forProject, dirtyIds: forProject === get().project ? [] : get().dirtyIds, computing: forProject !== get().project }),
    setActiveThread: (activeThread) => set({ activeThread }),
    ensureActiveThread() {
      const { project: p, activeThread } = get();
      if (!p) return '';
      if (activeThread && p.threads.some((t) => t.id === activeThread)) return activeThread;
      if (p.threads.length) return p.threads[0].id;
      const res = ensureThread(p.threads, '#24357A', 'Navy');
      get().update((pp) => ({ ...pp, threads: res.threads }));
      set({ activeThread: res.id });
      return res.id;
    },
    setComputing: (computing) => set({ computing }),
    setSaveState: (saveState) => set({ saveState }),
    setDialog: (dialog) => set(dialog === null ? { dialog, traceSource: null } : { dialog }),
    openTracer: (src = null) => set({ dialog: 'auto-digitize', traceSource: src }),
    setWarningsOpen: (warningsOpen) => set({ warningsOpen }),
    setSim: (s) => set({ sim: { ...get().sim, ...s } }),
    setPickPoint: (pickPoint) => set({ pickPoint }),
    setShapeKind: (shapeKind) => set({ shapeKind }),
    setFillMode: (fillMode) => set({ fillMode }),
    setGrid(patch) {
      const grid = { ...get().grid, ...patch };
      set({ grid });
      try {
        localStorage.setItem(PREFS_KEY, JSON.stringify(grid));
      } catch {
        /* not persisted */
      }
    },
    setEditingText: (editingTextId) => set(editingTextId ? { editingTextId, selection: [editingTextId] } : { editingTextId }),
    setSewPoint(id, which, pt) {
      mapSelected([id], (o) => ({ ...o, [which]: pt }));
      set({ pickPoint: null });
    },

    addObjects(objs, threads) {
      get().update((p) => ({ ...p, threads: threads ?? p.threads, objects: [...p.objects, ...objs] }), {
        dirty: objs.map((o) => o.id),
      });
      set({ selection: objs.map((o) => o.id) });
    },

    deleteSelected() {
      const sel = new Set(get().selection);
      if (!sel.size) return;
      get().update((p) => ({ ...p, objects: p.objects.filter((o) => !sel.has(o.id) || o.locked) }));
      set({ selection: [] });
    },

    duplicateSelected() {
      const { project, selection } = get();
      if (!project || !selection.length) return;
      const sel = new Set(selection);
      const regroup = new Map<string, string>();
      const copies = project.objects
        .filter((o) => sel.has(o.id))
        .map((o) => {
          if (o.group && !regroup.has(o.group)) regroup.set(o.group, newId('g'));
          return { ...translateObject(o, 50, 50), id: newId('o'), name: `${o.name} copy`, locked: false, group: o.group ? regroup.get(o.group) : undefined };
        });
      get().addObjects(copies);
    },

    moveObject(from, to) {
      get().update((p) => {
        if (from === to || from < 0 || from >= p.objects.length) return p;
        const objs = [...p.objects];
        const [o] = objs.splice(from, 1);
        objs.splice(Math.max(0, Math.min(objs.length, to)), 0, o);
        return { ...p, objects: objs };
      });
    },

    toggleVisible(id) {
      get().update((p) => ({ ...p, objects: p.objects.map((o) => (o.id === id ? { ...o, visible: !o.visible } : o)) }));
    },

    toggleLocked(id) {
      get().update((p) => ({ ...p, objects: p.objects.map((o) => (o.id === id ? { ...o, locked: !o.locked } : o)) }));
    },

    renameObject(id, name) {
      const n = name.trim();
      if (!n) return;
      get().update((p) => ({ ...p, objects: p.objects.map((o) => (o.id === id ? { ...o, name: n } : o)) }));
    },

    setObjectType(ids, type) {
      mapSelected(ids, (o) => {
        if (o.type === 'stitches' || o.type === type) return o;
        if (type === 'satin' && o.geometry.kind === 'polyline') return { ...o, type, params: { width: 30, ...o.params } };
        return { ...o, type };
      });
    },

    copyStyleFrom(id) {
      const o = get().project?.objects.find((x) => x.id === id);
      const style = o ? copyStyle(o) : null;
      if (style) set({ copiedStyle: style });
    },

    pasteStyleTo(ids) {
      const style = get().copiedStyle;
      if (style) mapSelected(ids, (o) => pasteStyle(o, style));
    },

    applySavedStyle(ids, style) {
      mapSelected(ids, (o) => pasteStyle(o, asCopied(style)));
    },

    slantSelected(deg) {
      if (!deg) return;
      mapSelected(get().selection, (o) => (o.text ? o : slantObject(o, deg)));
    },

    envelopeSelected(warp, amount) {
      mapSelected(get().selection, (o) => (o.text ? o : warp === 'globe' ? globeObject(o, amount) : envelopeObject(o, warp, amount)));
    },

    fillHolesIn(ids) {
      mapSelected(ids, fillHoles);
    },

    motifFromLine(targetId, lineId) {
      const p0 = get().project;
      const line = p0?.objects.find((o) => o.id === lineId);
      const target = p0?.objects.find((o) => o.id === targetId);
      if (!line || !target || target.locked || line.geometry.kind !== 'polyline') return false;
      const own = motifFromLine(line.geometry.points);
      if (!own) return false;
      const params = { ...target.params, motif: 'own', ownMotif: own, ...(target.type === 'run' ? { runStyle: 'motif' as const } : { fillPattern: 'motif' as const }) };
      get().update((p) => ({ ...p, objects: p.objects.filter((o) => o.id !== lineId).map((o) => (o.id === targetId ? { ...o, params, kept: undefined } : o)) }), { dirty: [targetId] });
      set({ selection: [targetId] });
      return true;
    },

    branchSelected(ids) {
      const b = newId('b');
      mapSelected(ids, (o) => (o.locked ? o : { ...o, branch: b }));
    },

    unbranch(ids) {
      mapSelected(ids, (o) => (o.branch ? { ...o, branch: undefined } : o));
    },

    roundCornersOf(ids, radius) {
      mapSelected(ids, (o) => (o.text || o.locked ? o : { ...o, geometry: roundCorners(o.geometry, radius), kept: undefined }));
    },

    splitIntoLetters(id) {
      const o = get().project?.objects.find((x) => x.id === id);
      if (!o || o.locked || o.geometry.kind !== 'compound' || o.geometry.parts.length < 2) return 0;
      const parts = o.geometry.parts;
      const group = newId('g');
      const letters: StitchObject[] = parts.map((part, i) => ({
        ...structuredClone(o),
        id: newId('o'),
        name: `${o.name} · part ${i + 1}`,
        geometry: { kind: 'compound', parts: [part] },
        text: undefined,
        kept: undefined,
        entry: undefined,
        exit: undefined,
        group,
      }));
      get().update((p) => {
        const at = p.objects.findIndex((x) => x.id === id);
        if (at < 0) return p;
        return { ...p, objects: [...p.objects.slice(0, at), ...letters, ...p.objects.slice(at + 1)] };
      });
      get().select(letters.map((x) => x.id));
      return letters.length;
    },

    setParams(ids, params, key) {
      mapSelected(ids, (o) => ({ ...o, params: { ...o.params, ...params } }), key);
    },

    setAdvanced(ids, adv, key) {
      mapSelected(ids, (o) => ({ ...o, advanced: { ...o.advanced, ...adv } }), key);
    },

    setObjectThread(ids, threadId) {
      mapSelected(ids, (o) => ({ ...o, thread: threadId }));
    },

    setSatinWidth(ids, width, key) {
      mapSelected(ids, (o) => setSatinWidth(o, width), key);
    },

    translateSelected(dx, dy, key) {
      mapSelected(get().selection, (o) => translateObject(o, Math.round(dx), Math.round(dy)), key);
    },

    scaleSelected(sx, sy, key) {
      const { project, selection } = get();
      if (!project) return;
      const objs = project.objects.filter((o) => selection.includes(o.id));
      const b = objectsBounds(objs);
      if (!b) return;
      const cx = (b.minX + b.maxX) / 2;
      const cy = (b.minY + b.maxY) / 2;
      mapSelected(selection, (o) => scaleObject(o, sx, sy, cx, cy), key);
    },

    rotateSelected(deg) {
      const { project, selection } = get();
      if (!project) return;
      const b = objectsBounds(project.objects.filter((o) => selection.includes(o.id)));
      if (!b) return;
      mapSelected(selection, (o) => rotateObject(o, deg, (b.minX + b.maxX) / 2, (b.minY + b.maxY) / 2));
    },

    flipSelected(axis) {
      const { project, selection } = get();
      if (!project) return;
      const b = objectsBounds(project.objects.filter((o) => selection.includes(o.id)));
      if (!b) return;
      mapSelected(selection, (o) => flipObject(o, axis, (b.minX + b.maxX) / 2, (b.minY + b.maxY) / 2));
    },

    alignSelected(to) {
      const { project } = get();
      if (!project) return;
      const objs = selectedObjects(get()).filter(editable);
      if (objs.length) get().replaceObjects(alignObjects(objs, to, project.hoop));
    },

    distributeSelected(axis) {
      const objs = selectedObjects(get()).filter(editable);
      if (objs.length >= 3) get().replaceObjects(distributeObjects(objs, axis));
    },

    groupSelected() {
      const sel = new Set(get().selection);
      if (sel.size < 2) return;
      const g = newId('g');
      get().update((p) => ({ ...p, objects: p.objects.map((o) => (sel.has(o.id) ? { ...o, group: g } : o)) }));
    },

    ungroupSelected() {
      const sel = new Set(get().selection);
      get().update((p) => {
        if (!p.objects.some((o) => sel.has(o.id) && o.group)) return p;
        return { ...p, objects: p.objects.map((o) => (sel.has(o.id) && o.group ? { ...o, group: undefined } : o)) };
      });
    },

    mirrorSelected(kind, gap, count) {
      const objs = selectedObjects(get());
      const copies = mirrorCopies(objs, kind, gap, count);
      if (copies.length) {
        get().addObjects(copies);
        set({ selection: [...objs.map((o) => o.id), ...copies.map((o) => o.id)] });
      }
    },

    closeShapes(ids) {
      mapSelected(ids, (o) => closeShape(o) ?? o);
    },

    guideFillByLine(fillId, lineId) {
      const p0 = get().project;
      const line = p0?.objects.find((o) => o.id === lineId);
      const fill = p0?.objects.find((o) => o.id === fillId);
      if (!line || !fill || fill.locked || line.geometry.kind !== 'polyline') return;
      const guide = line.geometry.points.map((q) => [q[0], q[1]] as Pt);
      get().update((p) => ({ ...p, objects: p.objects.filter((o) => o.id !== lineId).map((o) => (o.id === fillId ? { ...o, guide } : o)) }), { dirty: [fillId] });
      set({ selection: [fillId] });
    },

    carveFillByLine(fillId, lineId) {
      const p0 = get().project;
      const line = p0?.objects.find((o) => o.id === lineId);
      const fill = p0?.objects.find((o) => o.id === fillId);
      if (!line || !fill || fill.locked || line.geometry.kind !== 'polyline') return;
      const pts = line.geometry.points.map((q) => [q[0], q[1]] as Pt);
      get().update(
        (p) => ({ ...p, objects: p.objects.filter((o) => o.id !== lineId).map((o) => (o.id === fillId ? { ...o, carve: [...(o.carve ?? []), pts] } : o)) }),
        { dirty: [fillId] },
      );
      set({ selection: [fillId] });
    },

    clearCarve(ids) {
      mapSelected(ids, (o) => (o.carve ? { ...o, carve: undefined } : o));
    },

    redwork(ids) {
      const p0 = get().project;
      if (!p0) return 0;
      const set0 = new Set(ids);
      const objs = p0.objects.filter((o) => set0.has(o.id) && o.type === 'run' && !o.locked);
      if (!objs.length) return 0;
      const made = redworkObjects(objs);
      if (!made.length) return 0;
      const gone = new Set(objs.map((o) => o.id));
      const at = p0.objects.findIndex((o) => gone.has(o.id));
      get().update((p) => {
        const rest = p.objects.filter((o) => !gone.has(o.id));
        const before = p.objects.slice(0, at).filter((o) => !gone.has(o.id)).length;
        return { ...p, objects: [...rest.slice(0, before), ...made, ...rest.slice(before)] };
      }, { dirty: made.map((o) => o.id) });
      set({ selection: made.map((o) => o.id) });
      return made.length;
    },

    addColourBlend(id) {
      const p0 = get().project;
      const o = p0?.objects.find((x) => x.id === id);
      if (!p0 || !o || o.locked || o.type !== 'tatami') return;
      const blend = colourBlend(o, p0);
      get().update(
        (p) => {
          const objects = p.objects.map((x) => (x.id === id ? blend.base : x));
          objects.splice(objects.findIndex((x) => x.id === id) + 1, 0, blend.top);
          return { ...p, threads: blend.threads, objects };
        },
        { dirty: [id, blend.top.id] },
      );
      set({ selection: [blend.top.id] });
    },

    clearGuide(ids) {
      mapSelected(ids, (o) => (o.guide ? { ...o, guide: undefined } : o));
    },

    copyAroundCircle(count, radius) {
      const objs = selectedObjects(get());
      const copies = circleCopies(objs, Math.round(count), radius);
      if (copies.length) {
        get().addObjects(copies);
        set({ selection: [...objs.map((o) => o.id), ...copies.map((o) => o.id)] });
      }
    },

    copyInGrid(rows, cols, gapX, gapY) {
      const objs = selectedObjects(get());
      const copies = gridCopies(objs, Math.round(rows), Math.round(cols), gapX, gapY);
      if (copies.length) {
        get().addObjects(copies);
        set({ selection: [...objs.map((o) => o.id), ...copies.map((o) => o.id)] });
      }
    },

    addEcho(count, spacing) {
      const objs = selectedObjects(get());
      const echo = echoObject(objs, Math.max(1, Math.round(count)), spacing, get().ensureActiveThread());
      if (!echo) return;
      const last = Math.max(...objs.map((o) => get().project!.objects.indexOf(o)));
      get().update((p) => {
        const objects = [...p.objects];
        objects.splice(last + 1, 0, echo);
        return { ...p, objects };
      }, { dirty: [echo.id] });
      set({ selection: [echo.id] });
    },

    addPatchEdge(width) {
      const objs = selectedObjects(get());
      const edges = patchEdge(objs, width, get().ensureActiveThread());
      if (!edges.length) return;
      const last = Math.max(...objs.map((o) => get().project!.objects.indexOf(o)));
      get().update((p) => {
        const objects = [...p.objects];
        objects.splice(last + 1, 0, ...edges);
        return { ...p, objects };
      }, { dirty: edges.map((o) => o.id) });
      set({ selection: edges.map((o) => o.id) });
    },

    cutSelected(bridges) {
      const project = get().project;
      const objs = selectedObjects(get()).filter((o) => !o.locked);
      if (!project || !objs.length) return false;
      const cut = cutworkObjects(objs, project.threads, bridges);
      if (!cut.objects.length) return false;
      const gone = new Set(cut.used);
      get().update((p) => {
        const at = p.objects.findIndex((o) => gone.has(o.id));
        const before = p.objects.slice(0, at);
        const after = p.objects.slice(at).filter((o) => !gone.has(o.id));
        return { ...p, threads: cut.threads, objects: [...before, ...cut.objects, ...after] };
      }, { dirty: cut.objects.map((o) => o.id) });
      set({ selection: cut.objects.map((o) => o.id) });
      return true;
    },

    setRippleCenter(id, pt, key) {
      get().update((p) => ({ ...p, objects: p.objects.map((o) => (o.id === id && !o.locked ? { ...o, center: pt ?? undefined } : o)) }), { key, dirty: [id] });
    },

    makeEditable() {
      const p0 = get().project;
      if (!p0) return;
      const objects = p0.objects.flatMap((o) => (o.geometry.kind === 'stitches' ? stitchesToObjects(o) : [o]));
      get().update((p) => ({ ...p, source: 'design', objects }), { dirty: objects.map((o) => o.id) });
      set({ selection: [] });
    },

    regionToLine(id, spacing) {
      const o = get().project?.objects.find((x) => x.id === id);
      if (!o || o.locked) return;
      const lines = regionToLines(o, spacing);
      if (!lines.length) return;
      const group = lines.length > 1 ? newId('g') : undefined;
      const repl = lines.map((l) => ({ ...l, group }));
      get().update((p) => {
        const i = p.objects.findIndex((x) => x.id === id);
        const objects = [...p.objects];
        objects.splice(i, 1, ...repl);
        return { ...p, objects };
      }, { dirty: repl.map((l) => l.id) });
      set({ selection: repl.map((l) => l.id) });
    },

    addBackground(kind, margin) {
      const { project } = get();
      if (!project) return;
      const objs = selectedObjects(get());
      const bg = backgroundObject(objs.length ? objs : project.objects, project.hoop, kind, margin, get().ensureActiveThread());
      if (!bg) return;
      // Backgrounds sew first, under everything.
      get().update((p) => ({ ...p, objects: [bg, ...p.objects] }), { dirty: [bg.id] });
      set({ selection: [bg.id] });
    },

    scaleToFitHoop() {
      const { project, plan } = get();
      if (!project) return;
      const visible = project.objects.filter((o) => o.visible);
      // Stitched extents include pull compensation; geometry covers objects the engine skipped.
      const b = unionBounds(plan?.bounds ?? null, objectsBounds(visible));
      if (!b) return;
      const w = b.maxX - b.minX;
      const h = b.maxY - b.minY;
      // Leave a 2 mm margin inside the hoop.
      const s = Math.min((project.hoop.width - 40) / w, (project.hoop.height - 40) / h, 1);
      const cx = (b.minX + b.maxX) / 2;
      const cy = (b.minY + b.maxY) / 2;
      get().update(
        (p) => ({
          ...p,
          objects: p.objects.map((o) => translateObject(scaleObject(o, s, s, cx, cy), -cx, -cy)),
        }),
        { dirty: project.objects.map((o) => o.id) },
      );
    },

    autoOrderByColor() {
      get().update((p) => {
        // Stable grouping by the thread's first appearance keeps layering within each color.
        const order: string[] = [];
        for (const o of p.objects) if (!order.includes(o.thread)) order.push(o.thread);
        const objects = [...p.objects].sort((a, b) => order.indexOf(a.thread) - order.indexOf(b.thread));
        return objects.every((o, i) => o === p.objects[i]) ? p : { ...p, objects };
      });
    },

    convertToSatin(ids, width) {
      mapSelected(ids, (o) => runToSatin(o, width) ?? o);
    },

    knifeCut(a, b) {
      const { project, selection } = get();
      if (!project) return { cut: 0, reason: 'missed' };
      const A = [a[0], a[1]] as [number, number];
      const B = [b[0], b[1]] as [number, number];
      // Objects left out of view by "show one colour" can't be cut either.
      const hidden = soloHiddenIds(project, get().soloColor);
      const touched = project.objects.filter((o) => o.visible && !hidden?.has(o.id) && knifeTouches(o, A, B));
      if (!touched.length) return { cut: 0, reason: 'missed' };
      const sel = new Set(selection);
      const picked = touched.filter((o) => sel.has(o.id));
      // Nothing selected under the line: the knife cuts the object on top (sewn last).
      const targets = picked.length ? picked : [touched[touched.length - 1]];
      const pieces = new Map<string, StitchObject[]>();
      for (const o of targets) {
        const cut = knifeObject(o, A, B);
        if (cut) pieces.set(o.id, cut);
      }
      if (!pieces.size) {
        const reason = targets.every((o) => o.locked) ? 'locked' : targets.every((o) => o.geometry.kind === 'stitches') ? 'stitches' : 'not-across';
        return { cut: 0, reason };
      }
      const added = [...pieces.values()].flat();
      // Each piece takes the cut object's place in the sewing order.
      get().update((p) => ({ ...p, objects: p.objects.flatMap((o) => pieces.get(o.id) ?? [o]) }), { dirty: added.map((o) => o.id) });
      set({ selection: added.map((o) => o.id) });
      return { cut: pieces.size };
    },

    booleanSelected(op) {
      const { project, selection } = get();
      if (!project) return;
      const objs = project.objects.filter((o) => selection.includes(o.id) && areasOf(o.geometry).length > 0);
      if (objs.length < 2) return;
      const [first, ...rest] = objs;
      let result: Area[] = areasOf(first.geometry);
      const others = rest.flatMap((o) => areasOf(o.geometry));
      result = booleanAreas(result, others, op);
      const toPts = (pts: [number, number][]): Pt[] => pts.map(([x, y]) => [Math.round(x), Math.round(y)]);
      const merged: StitchObject = {
        ...first,
        id: newId('o'),
        name: `${first.name} ${op === 'union' ? '+ ' : '− '}${rest.map((r) => r.name).join(', ')}`,
        type: first.type === 'run' ? 'tatami' : first.type,
        geometry: { kind: 'compound', parts: result.map((a) => ({ points: toPts(a.outer), holes: a.holes.map(toPts) })) },
        text: undefined,
      };
      const removeIds = new Set(op === 'union' ? objs.map((o) => o.id) : [first.id]);
      get().update((p) => {
        const idx = p.objects.findIndex((o) => o.id === first.id);
        const kept = p.objects.filter((o) => !removeIds.has(o.id));
        const at = Math.min(idx, kept.length);
        kept.splice(at, 0, merged);
        return { ...p, objects: kept };
      }, { dirty: [merged.id] });
      set({ selection: [merged.id] });
    },

    offsetOutline(id, distance) {
      const o = get().project?.objects.find((x) => x.id === id);
      if (!o) return;
      const areas = offsetAreas(areasOf(o.geometry), distance);
      if (!areas.length) return;
      const toPts = (pts: [number, number][]): Pt[] => pts.map(([x, y]) => [Math.round(x), Math.round(y)]);
      const outline: StitchObject = {
        ...o,
        id: newId('o'),
        name: `${o.name} outline`,
        type: 'run',
        locked: false,
        geometry: { kind: 'compound', parts: areas.map((a) => ({ points: toPts(a.outer), holes: a.holes.map(toPts) })) },
        params: { stitchLength: 25, repeats: 1 },
        advanced: { tieIn: true, tieOff: true },
        text: undefined,
      };
      get().update((p) => {
        const idx = p.objects.findIndex((x) => x.id === id);
        const objects = [...p.objects];
        objects.splice(idx + 1, 0, outline);
        return { ...p, objects };
      }, { dirty: [outline.id] });
      set({ selection: [outline.id] });
    },

    addShadow(ids, direction, distance, hex) {
      const p = get().project;
      if (!p) return;
      const objs = p.objects.filter((o) => ids.includes(o.id));
      if (!objs.length) return;
      const { threads, id: thread } = ensureThread(p.threads, hex);
      const shadow = shadowOf(objs, { direction, distance, thread, id: newId('o') });
      if (!shadow) return;
      if (objs[0].group && objs.every((o) => o.group === objs[0].group)) shadow.group = objs[0].group;
      get().update((pp) => {
        // Sewn first, so it sits behind the shapes it belongs to.
        const at = Math.min(...objs.map((o) => pp.objects.findIndex((x) => x.id === o.id)).filter((i) => i >= 0));
        const objects = [...pp.objects];
        objects.splice(at, 0, shadow);
        return { ...pp, threads, objects };
      }, { dirty: [shadow.id] });
      set({ selection: [shadow.id] });
    },

    addLaydown(hex) {
      const p = get().project;
      if (!p) return false;
      const isLaydown = (o: StitchObject) => o.name === 'Laydown' && o.type === 'tatami';
      const { threads, id: thread } = ensureThread(p.threads, hex);
      const lay = laydownObject(p.objects.filter((o) => !isLaydown(o)), thread, newId('o'));
      if (!lay) return false;
      get().update((pp) => ({ ...pp, threads, objects: [lay, ...pp.objects.filter((o) => !isLaydown(o))] }), { dirty: [lay.id] });
      set({ selection: [lay.id] });
      return true;
    },

    replaceObject(obj, key) {
      get().update((p) => ({ ...p, objects: p.objects.map((o) => (o.id === obj.id ? obj : o)) }), { key, dirty: [obj.id] });
    },

    replaceObjects(objs, key) {
      const byId = new Map(objs.map((o) => [o.id, o]));
      get().update((p) => ({ ...p, objects: p.objects.map((o) => byId.get(o.id) ?? o) }), { key, dirty: objs.map((o) => o.id) });
    },

    setThreadChart(chart) {
      const p = get().project;
      if (!p || p.threadChart === chart) return 0;
      const threads = p.threads.map((t) => {
        const sw = nearestSwatch(t.hex, chart);
        return sw.code ? { ...t, hex: sw.hex, name: sw.name, chartCode: sw.code } : { ...t, chartCode: null };
      });
      get().update((pp) => ({ ...pp, threadChart: chart, threads }));
      return threads.filter((t) => t.chartCode).length;
    },

    addThread(hex, name) {
      const p = get().project;
      if (!p) return '';
      const res = ensureThread(p.threads, hex, name);
      if (res.threads !== p.threads) get().update((pp) => ({ ...pp, threads: res.threads }));
      return res.id;
    },

    updateThread(id, patch) {
      get().update(
        (p) => ({ ...p, threads: p.threads.map((t) => (t.id === id ? { ...t, ...patch } : t)) }),
        { key: `thread-${id}-${Object.keys(patch).join()}` },
      );
    },

    removeThread(id, replaceWith) {
      const p0 = get().project;
      if (!p0) return;
      const used = p0.objects.some((o) => o.thread === id);
      if (used && (!replaceWith || replaceWith === id || !p0.threads.some((t) => t.id === replaceWith))) return;
      const affected = used ? p0.objects.filter((o) => o.thread === id).map((o) => o.id) : [];
      get().update(
        (p) => ({
          ...p,
          threads: p.threads.filter((t) => t.id !== id),
          objects: used ? p.objects.map((o) => (o.thread === id ? { ...o, thread: replaceWith! } : o)) : p.objects,
        }),
        { dirty: affected },
      );
      if (get().activeThread === id) set({ activeThread: replaceWith ?? get().project?.threads[0]?.id ?? null });
    },

    orderForCaps() {
      get().update((p) => {
        const key = (o: StitchObject) => {
          const b = objectsBounds([o]);
          if (!b) return { d: 0, y: 0 };
          return { d: Math.abs((b.minX + b.maxX) / 2), y: -(b.minY + b.maxY) / 2 };
        };
        // Split into runs of the same thread (color blocks), sort each run, keep run order.
        const out: StitchObject[] = [];
        let run: StitchObject[] = [];
        const flush = () => {
          const keyed = run.map((o, i) => ({ o, i, k: key(o) }));
          keyed.sort((a, b) => a.k.d - b.k.d || a.k.y - b.k.y || a.i - b.i);
          out.push(...keyed.map((x) => x.o));
          run = [];
        };
        for (const o of p.objects) {
          if (run.length && run[0].thread !== o.thread) flush();
          run.push(o);
        }
        flush();
        return out.every((o, i) => o === p.objects[i]) ? p : { ...p, objects: out };
      });
    },

    setProjectFields(patch, key) {
      get().update((p) => ({ ...p, ...patch }), { key });
    },

    setBackdrop(b) {
      get().update((p) => ({ ...p, backdrop: b }));
    },

    updateBackdrop(patch, key) {
      get().update((p) => (p.backdrop ? { ...p, backdrop: { ...p.backdrop, ...patch } } : p), { key });
    },
  };
});

export function selectedObjects(s: Pick<EditorState, 'project' | 'selection'>): StitchObject[] {
  if (!s.project) return [];
  const sel = new Set(s.selection);
  return s.project.objects.filter((o) => sel.has(o.id));
}
