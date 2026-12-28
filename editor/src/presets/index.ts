import type { FileFormat, MachineBrand, ThreadChart, UnderlayType } from '../model/types';

export interface MachinePreset {
  id: MachineBrand;
  name: string;
  format: FileFormat | null;
  /** Label for the wizard card, e.g. "Saves as PES". */
  hint: string;
}

export const MACHINES: MachinePreset[] = [
  { id: 'brother', name: 'Brother', format: 'PES', hint: 'Saves as PES' },
  { id: 'janome', name: 'Janome', format: 'JEF', hint: 'Saves as JEF' },
  { id: 'bernina', name: 'Bernina', format: 'EXP', hint: 'Saves as EXP' },
  { id: 'husqvarna', name: 'Husqvarna Viking', format: 'VP3', hint: 'Saves as VP3' },
  { id: 'commercial', name: 'Commercial single-head', format: 'DST', hint: 'Saves as DST' },
  { id: 'other', name: 'Something else', format: null, hint: 'Choose the format at export' },
];

export interface HoopPreset {
  id: string;
  /** 0.1 mm */
  width: number;
  height: number;
  label: string;
  inches: string;
  /** Cap frames (sewn on a curved cap front). */
  cap?: boolean;
}

export const HOOPS: HoopPreset[] = [
  { id: '100x100', width: 1000, height: 1000, label: 'Small', inches: '4 × 4 in' },
  { id: '130x180', width: 1300, height: 1800, label: 'Medium', inches: '5 × 7 in' },
  { id: '160x260', width: 1600, height: 2600, label: 'Large', inches: '6 × 10 in' },
  { id: '200x300', width: 2000, height: 3000, label: 'Extra large', inches: '8 × 12 in' },
  { id: 'cap-130x60', width: 1300, height: 600, label: 'Cap frame', inches: '5 × 2.4 in', cap: true },
  { id: 'cap-360x70', width: 3600, height: 700, label: 'Wide cap 270°', inches: '14 × 2.75 in', cap: true },
];

/** A long hoop that clips on at several places; the machine sews one `field` of it at a time. */
export interface PositionHoop extends HoopPreset {
  field: { width: number; height: number };
  positions: number;
}

/** Multi-position hoops, by the sizes they are sold under. Upright: the long side is the height. */
export const LONG_HOOPS: PositionHoop[] = [
  { id: 'long-100x172', width: 1000, height: 1720, label: 'Long, 3 positions', inches: '4 × 6.75 in', field: { width: 1000, height: 1000 }, positions: 3 },
  { id: 'long-130x300', width: 1300, height: 3000, label: 'Long, 3 positions', inches: '5 × 12 in', field: { width: 1300, height: 1800 }, positions: 3 },
];

/** Flat hoops only (cap frames are chosen deliberately, never automatically). */
export const FLAT_HOOPS = HOOPS.filter((h) => !h.cap);

export function isCapHoop(id: string): boolean {
  return !!HOOPS.find((h) => h.id === id)?.cap;
}

export interface FabricPreset {
  id: string;
  name: string;
  /** Short card hint. */
  hint: string;
  /** Sidebar note. */
  note: string;
  /** Tatami row spacing, 0.1 mm. */
  rowSpacing: number;
  /** Satin stitch spacing, 0.1 mm. */
  satinDensity: number;
  fillUnderlay: UnderlayType;
  satinUnderlay: UnderlayType;
  /** Pull compensation, 0.1 mm. */
  pullComp: number;
  /** Swatch / realistic background colors. */
  color: string;
  weave: string;
  texture: 'plain' | 'twill' | 'denim' | 'knit' | 'fleece' | 'terry' | 'felt' | 'canvas';
  /** Cap fabrics: sew center-out and bottom-up. */
  cap?: boolean;
  /** Free-standing lace: the stabilizer washes away, so all parts must connect. */
  lace?: boolean;
}

/** What to put under and on top of a fabric, and which needle to sew it with. */
export interface FabricAdvice {
  stabilizer: string;
  needle: string;
  topping: string;
  tip: string;
}

/** Common embroidery practice for each fabric preset (by id). */
export const FABRIC_ADVICE: Record<string, FabricAdvice> = {
  cotton: { stabilizer: 'Medium tear-away', needle: '75/11 sharp', topping: 'None', tip: 'Hoop the fabric and stabilizer together, smooth and taut but not stretched.' },
  'cotton-twill': { stabilizer: 'Medium tear-away (cut-away for very dense designs)', needle: '75/11 sharp', topping: 'None', tip: 'Twill holds stitches well; pre-wash workwear so it does not shrink later.' },
  denim: { stabilizer: 'Heavy tear-away or medium cut-away', needle: '90/14 jeans or sharp', topping: 'None', tip: 'Slow the machine down on thick seams and keep designs away from them.' },
  knit: { stabilizer: 'Cut-away (no-show mesh), fused or sprayed to the knit', needle: '75/11 ballpoint', topping: 'Water-soluble film on textured knits', tip: 'Never stretch a knit when hooping, or the design puckers when it relaxes.' },
  fleece: { stabilizer: 'Cut-away', needle: '75/11 ballpoint', topping: 'Water-soluble film', tip: 'Float fleece on hooped stabilizer if the hoop would crush the pile.' },
  towel: { stabilizer: 'Tear-away, or water-soluble if the back shows', needle: '75/11 sharp', topping: 'Water-soluble film, always', tip: 'Float the towel on hooped stabilizer; hoop marks are hard to steam out of terry.' },
  felt: { stabilizer: 'Light tear-away', needle: '75/11 sharp', topping: 'None', tip: 'Felt does not fray, so patches can be cut close to the edge.' },
  canvas: { stabilizer: 'Heavy tear-away', needle: '90/14 sharp', topping: 'None', tip: 'Use a magnetic hoop or float the canvas if it is too thick to hoop.' },
  'cap-structured': { stabilizer: '3 oz cap tear-away behind the front panel', needle: '75/11 sharp (titanium lasts longer)', topping: 'None', tip: 'Use the cap frame and keep the design inside the front panel, clear of the seam.' },
  'cap-unstructured': { stabilizer: 'Heavy cap tear-away, two layers if the front is thin', needle: '75/11 sharp', topping: 'None', tip: 'Soft fronts flex: hoop them firmly in the cap frame and sew slower.' },
  lace: { stabilizer: 'Two layers of heavy water-soluble (fibrous wash-away)', needle: '75/11 sharp', topping: 'None', tip: 'Use the same thread in the bobbin as on top, and rinse the lace well, then pin it flat to dry.' },
};

export const FABRICS: FabricPreset[] = [
  {
    id: 'cotton', name: 'Cotton (woven)', hint: 'Standard density',
    note: 'Standard tatami density and a center-run underlay.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'center-run', satinUnderlay: 'center-run', pullComp: 2,
    color: '#E6E2D8', weave: '#D4CFC2', texture: 'plain',
  },
  {
    id: 'cotton-twill', name: 'Cotton twill', hint: 'Caps, bags, workwear',
    note: 'Medium density with edge-run underlay. A good default for caps, bags and workwear.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'edge-run', satinUnderlay: 'edge-run+zigzag', pullComp: 3,
    color: '#D9D2C3', weave: '#C7BFAC', texture: 'twill',
  },
  {
    id: 'denim', name: 'Denim', hint: 'More pull compensation',
    note: 'Slightly denser fills and more pull compensation to hold the heavier weave.',
    rowSpacing: 3, satinDensity: 3, fillUnderlay: 'edge-run', satinUnderlay: 'edge-run+zigzag', pullComp: 4,
    color: '#3F5B8F', weave: '#2E4673', texture: 'denim',
  },
  {
    id: 'knit', name: 'Knit / T-shirt', hint: 'Lighter fill, extra underlay',
    note: 'Lighter fills and zigzag underlay so the knit does not stretch. Use a cut-away stabilizer.',
    rowSpacing: 5, satinDensity: 4, fillUnderlay: 'zigzag', satinUnderlay: 'edge-run+zigzag', pullComp: 4,
    color: '#8E99A6', weave: '#7B8694', texture: 'knit',
  },
  {
    id: 'fleece', name: 'Fleece', hint: 'Tack-down underlay for pile',
    note: 'Tack-down underlay keeps stitches on top of the pile.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'tatami', satinUnderlay: 'edge-run+zigzag', pullComp: 3,
    color: '#B24A5B', weave: '#9C3D4D', texture: 'fleece',
  },
  {
    id: 'towel', name: 'Towel / terry', hint: 'Knock-down layer first',
    note: 'Sews a light knock-down layer first so loops do not poke through.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'knock-down', satinUnderlay: 'knock-down', pullComp: 3,
    color: '#EEEAE1', weave: '#DCD7CB', texture: 'terry',
  },
  {
    id: 'felt', name: 'Felt', hint: 'Stable, light underlay',
    note: 'Stable fabric: light underlay and standard density.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'center-run', satinUnderlay: 'center-run', pullComp: 2,
    color: '#5B8662', weave: '#527A58', texture: 'felt',
  },
  {
    id: 'canvas', name: 'Canvas', hint: 'Totes, heavy fabric',
    note: 'Heavy fabric: standard density with extra pull compensation.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'edge-run', satinUnderlay: 'edge-run+zigzag', pullComp: 5,
    color: '#C8B48F', weave: '#B39E78', texture: 'canvas',
  },
  {
    id: 'cap-structured', name: 'Cap · structured', hint: 'Stiff front, buckram backing', cap: true,
    note: 'Structured caps: edge-run and zigzag underlay hold the stiff front, with extra pull compensation. Sew from the center out and bottom up, and keep lettering at least 6 mm tall.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'edge-run+zigzag', satinUnderlay: 'edge-run+zigzag', pullComp: 5,
    color: '#2F3B52', weave: '#27324A', texture: 'twill',
  },
  {
    id: 'cap-unstructured', name: 'Cap · unstructured', hint: 'Soft "dad" caps', cap: true,
    note: 'Soft caps flex while sewing: tatami underlay, more pull compensation and a firm tear-away backing. Sew from the center out and bottom up.',
    rowSpacing: 4, satinDensity: 4, fillUnderlay: 'tatami', satinUnderlay: 'edge-run+zigzag', pullComp: 6,
    color: '#8A7A62', weave: '#7A6B54', texture: 'twill',
  },
  {
    id: 'lace', name: 'Free-standing lace', hint: 'Water-soluble stabilizer', lace: true,
    note: 'Sewn on water-soluble stabilizer that washes away: a crossing lattice underlay locks the stitches together and satin edges get heavy underlay. Every part must touch another, or it falls apart.',
    rowSpacing: 4, satinDensity: 3.5, fillUnderlay: 'lattice', satinUnderlay: 'edge-run+zigzag', pullComp: 1,
    color: '#DCE7EC', weave: '#C9D7DE', texture: 'plain',
  },
];

/** Thread charts, most used first. Colours: presets/threadCharts.json (Brother and Janome from the machine palettes). */
export const THREAD_CHARTS: { id: ThreadChart; name: string }[] = [
  { id: 'madeira', name: 'Madeira Rayon' },
  { id: 'madeira-polyneon', name: 'Madeira Polyneon' },
  { id: 'isacord', name: 'Isacord' },
  { id: 'robison-anton', name: 'Robison-Anton Rayon' },
  { id: 'robison-anton-poly', name: 'Robison-Anton Polyester' },
  { id: 'sulky', name: 'Sulky Rayon' },
  { id: 'sulky-poly', name: 'Sulky Polyester' },
  { id: 'gunold', name: 'Gunold Polyester' },
  { id: 'marathon', name: 'Marathon Rayon' },
  { id: 'marathon-poly', name: 'Marathon Polyester' },
  { id: 'floriani', name: 'Floriani Polyester' },
  { id: 'mettler', name: 'Mettler Poly Sheen' },
  { id: 'brother', name: 'Brother' },
  { id: 'janome', name: 'Janome' },
  { id: 'viking', name: 'Husqvarna Viking' },
  { id: 'coats-alcazar', name: 'Coats Alcazar' },
  { id: 'hemingworth', name: 'Hemingworth' },
  { id: 'fil-tec-glide', name: 'Fil-Tec Glide' },
  { id: 'simthread', name: 'Simthread Polyester' },
  { id: 'threadart', name: 'ThreadArt' },
  { id: 'royal', name: 'Royal Polyester' },
  { id: 'gutermann', name: 'Gütermann Creativ Dekor' },
  { id: 'dmc', name: 'DMC (hand embroidery)' },
  { id: 'anchor', name: 'Anchor (hand embroidery)' },
];

export const UNDERLAY_OPTIONS: { id: UnderlayType; name: string }[] = [
  { id: 'none', name: 'None' },
  { id: 'center-run', name: 'Center run' },
  { id: 'edge-run', name: 'Edge run' },
  { id: 'zigzag', name: 'Zigzag' },
  { id: 'edge-run+zigzag', name: 'Edge run + zigzag' },
  { id: 'tatami', name: 'Tatami' },
  { id: 'knock-down', name: 'Knock-down' },
  { id: 'lattice', name: 'Lace lattice' },
];

export const DEFAULT_SPM = 800;

export function getFabric(id: string): FabricPreset {
  return FABRICS.find((f) => f.id === id) ?? FABRICS[1];
}

export function getMachine(id: string): MachinePreset {
  return MACHINES.find((m) => m.id === id) ?? MACHINES[5];
}

export function hoopLabel(h: { width: number; height: number }): string {
  return `${fmtMm(h.width)} × ${fmtMm(h.height)}`;
}

function fmtMm(units: number): string {
  const mm = units / 10;
  return Number.isInteger(mm) ? String(mm) : mm.toFixed(1);
}
