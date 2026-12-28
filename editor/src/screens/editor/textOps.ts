import { toast } from '../../components/ui';
import { defaultTextSpec, layoutText, loadSpecFont, makeTextObject, pathMiddle, textLetters, textObjectName } from '../../importers/lettering';
import { geometryBounds } from '../../engine/geom';
import { newId } from '../../model/project';
import { boxCorners, monogramBorder, monogramOrnaments, type MonogramBorder, type MonogramOrnament } from '../../model/monogram';
import type { Pt, TextSpec } from '../../model/types';
import { useEditor } from '../../store/editor';

const pending = new Map<string, number>();

/**
 * Change a lettering object's text settings and re-lay its outlines.
 * Font loading is async; a newer edit to the same object wins over an older one.
 */
export async function applyTextSpec(id: string, patch: Partial<TextSpec>, key?: string): Promise<void> {
  const cur = useEditor.getState().project?.objects.find((o) => o.id === id);
  if (!cur?.text) return;
  const next: TextSpec = { ...cur.text, ...patch };
  // Changes to single letters only carry over while the letters line up the same way.
  if (patch.content !== undefined && next.letters && textLetters(next).length !== textLetters(cur.text).length) next.letters = undefined;
  const my = (pending.get(id) ?? 0) + 1;
  pending.set(id, my);
  try {
    const font = await loadSpecFont(next);
    if (pending.get(id) !== my) return;
    const latest = useEditor.getState().project?.objects.find((o) => o.id === id);
    if (!latest?.text) return;
    useEditor.getState().replaceObject(
      {
        ...latest,
        text: next,
        name: patch.content !== undefined ? textObjectName(next.content) : latest.name,
        geometry: layoutText(font, next),
      },
      key,
    );
  } catch {
    if (pending.get(id) === my) toast('Could not load that font. Check your connection and try again.', 'error');
    throw new Error('font');
  }
}

/**
 * Text on a line: the lettering's baseline follows the line (which is used up). A line drawn
 * right to left is turned around so the letters read left to right, upright.
 */
export async function putTextOnLine(textId: string, lineId: string): Promise<void> {
  const st = useEditor.getState();
  const cur = st.project?.objects.find((o) => o.id === textId);
  const line = st.project?.objects.find((o) => o.id === lineId);
  if (!cur?.text || cur.locked || !line || line.geometry.kind !== 'polyline' || line.geometry.points.length < 2) return;
  let pts = line.geometry.points.map((q) => [q[0], q[1]] as Pt);
  if (pts[pts.length - 1][0] < pts[0][0]) pts = pts.reverse();
  const [mx, my] = pathMiddle(pts).map(Math.round);
  const next: TextSpec = { ...cur.text, x: mx, y: my, path: pts.map(([px, py]) => [px - mx, py - my] as Pt), arc: 0, shape: undefined, rotation: undefined };
  try {
    const font = await loadSpecFont(next);
    const latest = useEditor.getState().project?.objects.find((o) => o.id === textId);
    if (!latest?.text) return;
    useEditor.getState().update(
      (p) => ({ ...p, objects: p.objects.filter((o) => o.id !== lineId).map((o) => (o.id === textId ? { ...latest, text: next, geometry: layoutText(font, next) } : o)) }),
      { dirty: [textId] },
    );
    useEditor.getState().select([textId]);
  } catch {
    toast('Could not load that font. Check your connection and try again.', 'error');
  }
}

export type MonogramStyle = 'classic' | 'block';

/**
 * Three-letter monogram at the hoop center, grouped. Classic: the middle letter (the family
 * initial) is larger; block: all letters the same size. Ornaments go around the letters and a
 * border around both.
 */
export async function addMonogram(
  initials: string,
  style: MonogramStyle,
  height: number,
  font = 'roboto-slab',
  extras: { ornament?: MonogramOrnament; border?: MonogramBorder } = {},
): Promise<void> {
  const letters = Array.from(initials.trim()).slice(0, 3);
  if (!letters.length) return;
  const s = useEditor.getState();
  const thread = s.ensureActiveThread();
  const sizes = letters.map((_, i) => (style === 'classic' && letters.length === 3 ? (i === 1 ? height : Math.round(height * 0.62)) : height));
  const f = await loadSpecFont({ font });
  const gap = Math.round(height * 0.12);
  // Lay out each letter, then place them side by side, centered on the hoop, sharing a middle line.
  const laid = letters.map((ch, i) => {
    const spec = { ...defaultTextSpec(0, 0, ch), font, height: sizes[i] };
    const b = geometryBounds(layoutText(f, spec)) ?? { minX: 0, maxX: sizes[i] * 0.7, minY: -sizes[i], maxY: 0 };
    return { spec, w: b.maxX - b.minX, cx: (b.minX + b.maxX) / 2 };
  });
  const total = laid.reduce((t, l) => t + l.w, 0) + gap * (laid.length - 1);
  let x = -total / 2;
  const group = newId('g');
  const objs = laid.map((l) => {
    const spec = { ...l.spec, x: Math.round(x + l.w / 2 - l.cx), y: Math.round(l.spec.height / 2) };
    x += l.w + gap;
    return { ...makeTextObject(spec, layoutText(f, spec), thread), group };
  });
  // The letters' box, for the ornaments and border to fit around.
  const box = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  for (const o of objs) {
    const b = geometryBounds(o.geometry);
    if (!b) continue;
    box.minX = Math.min(box.minX, b.minX);
    box.minY = Math.min(box.minY, b.minY);
    box.maxX = Math.max(box.maxX, b.maxX);
    box.maxY = Math.max(box.maxY, b.maxY);
  }
  if (!Number.isFinite(box.minX)) {
    s.addObjects(objs);
    return;
  }
  const orn = monogramOrnaments(extras.ornament ?? 'none', box, height, thread, group);
  const border = monogramBorder(extras.border ?? 'none', [...boxCorners(box), ...orn.points], height, thread, group);
  // Ornaments first, then the letters, then the border on top.
  s.addObjects([...orn.objects, ...objs, ...(border ? [border] : [])]);
}
