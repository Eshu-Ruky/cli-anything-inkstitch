/**
 * tatami.ninja project format: objects, not stitches.
 * All lengths are integers in 0.1 mm units. Origin = hoop center, +y down.
 */

export type Pt = [number, number];

export interface Ring {
  points: Pt[];
  holes?: Pt[][];
}

export type RailGeometry =
  | { kind: 'circle'; cx: number; cy: number; r: number }
  | { kind: 'polyline'; points: Pt[] };

export type Geometry =
  | { kind: 'circle'; cx: number; cy: number; r: number }
  | { kind: 'polygon'; points: Pt[]; holes?: Pt[][] }
  | { kind: 'polyline'; points: Pt[] }
  | { kind: 'compound'; parts: Ring[] }
  | { kind: 'satin'; railA: RailGeometry; railB: RailGeometry; rungs: 'auto' | [Pt, Pt][] }
  /** Raw stitches from an opened stitch file: flat [x, y, cmd, x, y, cmd, …]. */
  | { kind: 'stitches'; data: number[] };

export type FillPattern = 'rows' | 'radial' | 'spiral' | 'circles' | 'net' | 'zigzag-net' | 'cross' | 'lines' | 'motif' | 'stipple' | 'echo' | 'x-stitch' | 'tartan' | 'hexagon' | 'ripple' | 'knots';

/** Tatami textures: needle points shifted row by row so they line up into a pattern (program split). */
export type FillTexture = 'none' | 'zigzag' | 'swell' | 'steps' | 'herringbone' | 'diamond' | 'basket' | 'scales';

export type RunStyle = 'single' | 'triple' | 'back' | 'hand' | 'stem' | 'chain' | 'candlewick' | 'e' | 'v' | 'motif' | 'couch' | 'rope2' | 'rope3' | 'knot' | 'cut';

export type StitchType = 'run' | 'satin' | 'tatami' | 'contour' | 'applique' | 'stitches';

export type UnderlayType =
  | 'none'
  | 'center-run'
  | 'edge-run'
  | 'zigzag'
  | 'edge-run+zigzag'
  | 'tatami'
  | 'knock-down'
  | 'lattice';

export interface ObjectParams {
  /** Tatami fill angle in degrees. */
  angleDeg?: number;
  /** Fill pattern for tatami objects (default: rows). */
  fillPattern?: FillPattern;
  /** Line spacing of open patterns (net, zigzag net, cross), or the gap between motif rows (0.1 mm). */
  patternSpacing?: number;
  /** Appliqué: how the fabric edge is covered. */
  coverStyle?: 'satin' | 'zigzag' | 'e' | 'v' | 'none';
  /** Appliqué: tack-down stitch. */
  tackdown?: 'run' | 'zigzag';
  /**
   * Appliqué machine stops: 'both' (default) stops to place the fabric and again to trim it;
   * 'precut' stops once to place a piece cut beforehand; 'trim' sews no placement line (the
   * fabric is laid over the hoop first) and stops once to trim; 'none' never stops.
   */
  applStops?: 'both' | 'precut' | 'trim' | 'none';
  /** Appliqué fabric colour, shown under the stitches in the preview. */
  fabricColor?: string;
  /** Appliqué: leave the edge uncovered where shapes sewn later lie over it (partial appliqué). */
  partialCover?: boolean;
  /**
   * Tatami with open rows that let the fabric show (trapunto): no underlay, and the thread goes
   * from row to row round the edge instead of across the fabric.
   */
  trapunto?: boolean;
  /** Stipple and scattered knots: layout seed (change for a different one). */
  seed?: number;
  /** Motif id for motif fills and motif runs. */
  motif?: string;
  /** Motif cell width (0.1 mm). */
  motifSize?: number;
  /** Your own motif (motif 'own'), drawn as a line: points in a unit cell, and the cell's height / width. */
  ownMotif?: { pts: [number, number][]; aspect: number };
  /** Tatami: random stitch offsets per row instead of the regular brick (hides lines). */
  randomShift?: boolean;
  /** Tatami: needle points line up into a pattern (zigzag, swell, steps, herringbone). */
  texture?: FillTexture;
  /** Size of a texture from crest to crest, or a herringbone column's width (0.1 mm). */
  textureSize?: number;
  /** Tatami fade: row spacing grows from rowSpacing to this at the far side, across the rows (0.1 mm; 0 = off). */
  fadeTo?: number;
  /** Fade the other way round: dense at the far side, open at the near side. */
  fadeReverse?: boolean;
  /**
   * Satin for 3D puff foam: dense, no underlay, short stitches off, and the open ends of each
   * column closed with stitches that cut the foam there.
   */
  puff?: boolean;
  /** Tatami row spacing (0.1 mm). */
  rowSpacing?: number;
  /** Stitch length (0.1 mm) for run and tatami. */
  stitchLength?: number;
  /** Run repeats: 1 = single, 3 = triple/bean. */
  repeats?: number;
  /** Decorative run style (default: single, or triple when repeats = 3). */
  runStyle?: RunStyle;
  /** Width of stem, chain, rope and E/V stitches, and the size of candlewick and French knots (0.1 mm). */
  styleWidth?: number;
  /** Candlewick and French knots along a line: distance from knot to knot (0.1 mm). */
  knotSpacing?: number;
  /** Cut line: which cutwork needle this is, 1 to 4 (engine/cutwork.ts). It cuts only the directions it can. */
  cutNeedle?: number;
  /** Cut line: how many bridges to leave in each closed cut, and how wide they are (0.1 mm). */
  cutBridges?: number;
  cutBridge?: number;
  /** Satin density: spacing between satin stitches (0.1 mm). */
  density?: number;
  /** Satin width (0.1 mm) when the satin follows a single path/outline. */
  width?: number;
  shortStitches?: boolean;
  /** Satin on a filled shape: follow its strokes (best for small lettering). */
  strokeSatin?: boolean;
  /** Split satin stitches wider than this (0.1 mm). */
  splitAbove?: number;
  /** Contour fill line spacing (0.1 mm). */
  contourSpacing?: number;
  /**
   * Run lines sewn more than once along their whole length: 'backtrack' sews each line and
   * back again (ends where it began), 'repeat' sews it there, back and there again.
   */
  pathRepeat?: 'none' | 'backtrack' | 'repeat';
  /**
   * How satin columns are sewn: plain, open zigzag, S-stitch (each pass curves like an S),
   * swirl (stitches lean back and forth along the column), fur (one ragged edge) or merrow
   * (slanted bites bound along the inside, like the overlocked edge of a patch).
   */
  satinStyle?: 'plain' | 'zigzag' | 's' | 'swirl' | 'fur' | 'merrow';
  /** Satin spacing follows the column's width: closer where narrow, more open where wide. */
  autoSpacing?: boolean;
  /**
   * Satin along a line, at sharp corners: 'mitre' (default) turns the corner in one column;
   * 'lap' ends the column at the corner and starts a new one over it, for crisp square corners.
   */
  satinCorners?: 'mitre' | 'lap';
  /** Satin spacing at the far end of the column (0.1 mm): spacing changes evenly from `density` to this. */
  densityEnd?: number;
  /** Order the parts of a satin shape (the letters of lettering) are sewn in. Default: nearest next. */
  partOrder?: 'nearest' | 'ltr' | 'rtl' | 'center';
}

export interface AdvancedParams {
  underlay?: 'inherit' | UnderlayType;
  pullComp?: 'inherit' | number;
  tieIn?: boolean;
  tieOff?: boolean;
  trimBefore?: boolean;
  trimAfter?: boolean;
  /** Stop the machine before this object, without a colour change (to add fabric, foam, a patch…). */
  stopBefore?: boolean;
  /** A second underlay sewn after the first (e.g. edge run, then zigzag). */
  underlay2?: UnderlayType;
  /** Shortest stitch (0.1 mm): shorter ones are merged into the next. 0 or unset keeps them all. */
  minStitch?: number;
}

export type TextWarp = 'arch' | 'bulge' | 'pinch' | 'wave' | 'rise' | 'peak' | 'valley' | 'fall' | 'flag' | 'bridge' | 'cone';

export interface LetterAdjust {
  dx?: number;
  dy?: number;
  scale?: number;
  rotate?: number;
}

export interface TextSpec {
  /** The text; a newline starts a new line. */
  content: string;
  /** Built-in font id (e.g. `geist`) or a Google Font as `gf:<fontsource id>`. */
  font: string;
  /** Font weight for Google Fonts (built-ins have one weight). */
  weight?: number;
  /** Cap height in 0.1 mm. */
  height: number;
  /** Extra letter spacing in 0.1 mm. */
  spacing: number;
  /** Lean of the letters in degrees (positive leans right, like italics). */
  slant?: number;
  /** Letters stacked top to bottom, one under the other. */
  vertical?: boolean;
  /**
   * Extra stroke thickness in 0.1 mm: every letter's outline moves out by half of it on each
   * side (negative makes the letters thinner). Works with any font. Default 0.
   */
  thickness?: number;
  /** Arc radius in 0.1 mm; 0 = straight baseline. Negative curves downward. */
  arc: number;
  /**
   * Text on a line: the baseline follows these points (relative to x, y, before rotation);
   * overrides arc and shape. The text is centered on the line and runs on past its ends.
   */
  path?: Pt[];
  /** With a path: the letters hang below the line instead of standing on it. */
  pathBelow?: boolean;
  /** Text around a whole circle (radius fits the text) or on a spiral (starts at |arc|). */
  shape?: 'circle' | 'spiral';
  /** Envelope distortion of the letters. */
  warp?: TextWarp;
  /** Warp strength, 0–100 (%). */
  warpAmount?: number;
  /** Baseline center. */
  x: number;
  y: number;
  /** Alignment of the lines when the text has more than one (default center). */
  align?: 'left' | 'center' | 'right';
  /** Baseline-to-baseline distance between lines in 0.1 mm (default 1.6 × height). */
  lineSpacing?: number;
  /**
   * Changes to single letters, by letter number (counting every letter of every line, spaces
   * included): moved by dx, dy (0.1 mm, along and across the baseline), sized by scale (1 = as
   * is) and turned by rotate (degrees, counter-clockwise) about the letter's middle.
   */
  letters?: (LetterAdjust | null)[];
  /** Turn of the whole lettering in degrees, counter-clockwise on screen, about the baseline center. */
  rotation?: number;
}

export interface StitchObject {
  id: string;
  name: string;
  type: StitchType;
  thread: string;
  visible: boolean;
  locked: boolean;
  geometry: Geometry;
  params: ObjectParams;
  advanced: AdvancedParams;
  /** Optional entry and exit points (v1 sequencing). */
  entry?: Pt | null;
  exit?: Pt | null;
  /** Present on lettering objects; geometry holds the computed glyph outlines. */
  text?: TextSpec;
  /** Tatami rows: follow this line instead of one straight angle (curved fill). */
  guide?: Pt[] | null;
  /** Tatami: lines carved into the fill (every row has a needle point on them, so they show as grooves). */
  carve?: Pt[][] | null;
  /** Ripple fill: the point the rings close in on (default: the shape's middle). */
  center?: Pt | null;
  /** Objects sharing a group id select and move together. */
  group?: string;
  /**
   * Branching: objects of one colour sharing a branch id are joined by travel stitches that
   * run under the next objects of the branch, instead of a jump and a trim.
   */
  branch?: string;
  /** Stitches this part came from (an opened stitch file made editable). See engine/kept.ts. */
  kept?: KeptStitches;
}

/** A part's original stitches and the shape and settings they were made for. */
export interface KeptStitches {
  /** Flat [x, y, cmd, …], like Geometry 'stitches'. */
  data: number[];
  type: StitchType;
  geometry: Geometry;
  params: ObjectParams;
  advanced?: AdvancedParams;
}

/** How a thread shines in the realistic view. Rayon (the default) is bright, matte is flat, metallic glitters. */
export type ThreadFinish = 'rayon' | 'matte' | 'metallic';

export interface Thread {
  id: string;
  name: string;
  hex: string;
  chartCode: string | null;
  finish?: ThreadFinish;
}

export interface Backdrop {
  dataUrl: string;
  /** Top-left corner and size, 0.1 mm. */
  x: number;
  y: number;
  width: number;
  height: number;
  opacity: number;
  locked: boolean;
  visible: boolean;
}

export type MachineBrand = 'brother' | 'janome' | 'bernina' | 'husqvarna' | 'commercial' | 'other';
export type FileFormat = 'PES' | 'DST' | 'JEF' | 'EXP' | 'VP3' | 'XXX' | 'HUS';
/** A thread brand's colour chart (presets THREAD_CHARTS lists them). */
export type ThreadChart = string;

export interface Project {
  format: 'tatami-project';
  version: 1;
  id?: string;
  name: string;
  units: 'mm' | 'in';
  machine: { brand: MachineBrand; defaultFormat: FileFormat | null };
  hoop: { id: string; width: number; height: number };
  fabricPreset: string;
  threadChart: ThreadChart;
  threads: Thread[];
  objects: StitchObject[];
  backdrop?: Backdrop | null;
  /** Cut fills where later objects sew over them. */
  removeHidden?: boolean;
  /** Sew a loop of long basting stitches around the design first, to hold the fabric down. */
  basting?: boolean;
  /** Moves longer than this cut the thread (0.1 mm). Default 3 mm. */
  trimAbove?: number;
  /**
   * The hoop is turned 90° on screen (its width and height are swapped) for a wide design.
   * Machine files are turned back, so the design sews in the hoop as the machine holds it.
   */
  hoopTurned?: boolean;
  /** Machine speed used for sew-time estimates (stitches per minute). */
  spm?: number;
  /** 'stitch-file' projects come from an opened DST/PES: recolor only. */
  source?: 'design' | 'stitch-file';
  sourceFileName?: string;
}

/** Machine command codes in the engine output. */
export const CMD = {
  STITCH: 0,
  JUMP: 1,
  TRIM: 2,
  COLOR_CHANGE: 3,
  STOP: 4,
  END: 5,
} as const;
export type Cmd = (typeof CMD)[keyof typeof CMD];

export interface ObjectStat {
  id: string;
  /** Number of needle penetrations (STITCH commands) belonging to the object. */
  stitches: number;
  /** Command index range [start, end). */
  start: number;
  end: number;
  bounds: Bounds | null;
}

export interface Bounds {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

/** Engine output: a flat command list in 0.1 mm units. */
export interface StitchPlan {
  /** Objects skipped because they are too large or dense to stitch safely. */
  skipped?: string[];
  /** True when the plan stopped early at the stitch limit. */
  truncated?: boolean;
  xs: Int32Array;
  ys: Int32Array;
  cmds: Uint8Array;
  /** Object index (into project.objects) per command, -1 for connectors. */
  obj: Int32Array;
  /** Thread id of each color block, in sewing order. */
  colorBlocks: string[];
  objectStats: ObjectStat[];
  bounds: Bounds | null;
  stitchCount: number;
  jumps: number;
  trims: number;
  colorChanges: number;
  stops: number;
}

/** What the file writers need. */
export interface StitchPattern {
  name: string;
  xs: Int32Array | number[];
  ys: Int32Array | number[];
  cmds: Uint8Array | number[];
  /** One entry per color block, in order. */
  threads: { hex: string; name: string; chartCode?: string | null; brand?: string }[];
}
