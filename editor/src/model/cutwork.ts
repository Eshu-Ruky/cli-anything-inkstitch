/**
 * Cutwork: shapes and lines become cut lines for a set of four cutting needles. Each needle
 * gets its own object and its own thread colour, so the machine stops to change needles. All
 * four follow the same outline and cut only their own directions (engine/cutwork.ts), so they
 * stay right when the group is moved, sized or turned.
 */
import { CUT_NEEDLES } from '../engine/cutwork';
import { areasOf } from '../engine/geom';
import { newId } from './project';
import type { Geometry, Pt, StitchObject, Thread } from './types';

export const isCut = (o: StitchObject) => o.type === 'run' && o.params.runStyle === 'cut';
export const CUT_NAME = (needle: number) => `Cutting needle ${needle}`;

/** The outline or line to cut along; null for raw stitches. */
function cutPath(o: StitchObject): Geometry | null {
  if (o.geometry.kind === 'stitches') return null;
  if (o.geometry.kind !== 'satin') return o.geometry;
  const toPts = (r: [number, number][]) => r.map(([x, y]) => [Math.round(x), Math.round(y)] as Pt);
  const parts = areasOf(o.geometry).map((a) => ({ points: toPts(a.outer), holes: a.holes.map(toPts) }));
  return parts.length ? { kind: 'compound', parts } : null;
}

export function cutworkObjects(objs: StitchObject[], threads: Thread[], bridges: number): { objects: StitchObject[]; threads: Thread[]; used: string[] } {
  const from = objs.map((o) => ({ o, geometry: isCut(o) ? null : cutPath(o) })).filter((x): x is { o: StitchObject; geometry: Geometry } => !!x.geometry);
  const all = [...threads];
  const objects: StitchObject[] = [];
  const group = newId('g');
  if (from.length)
    CUT_NEEDLES.forEach(({ hex }, i) => {
      const needle = i + 1;
      // By name, not colour: a sewing thread of the same colour must not end up in a cutting needle.
      let thread = all.find((t) => t.name === CUT_NAME(needle));
      if (!thread) {
        let n = all.length + 1;
        while (all.some((t) => t.id === `t${n}`)) n++;
        thread = { id: `t${n}`, name: CUT_NAME(needle), hex: hex.toUpperCase(), chartCode: null };
        all.push(thread);
      }
      for (const { o, geometry } of from)
        objects.push({
          id: newId('o'),
          name: `${o.name}, cut ${needle}`,
          type: 'run',
          thread: thread.id,
          visible: true,
          locked: false,
          geometry,
          params: { runStyle: 'cut', cutNeedle: needle, cutBridges: bridges },
          advanced: { tieIn: false, tieOff: false },
          group,
        });
    });
  return { objects, threads: all, used: from.map((x) => x.o.id) };
}
