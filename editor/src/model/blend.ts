import { resolveParams } from '../engine/objects';
import { ensureThread, newId } from './project';
import type { Project, StitchObject, Thread } from './types';

/**
 * Colour blend (two-colour gradient): the fill thins out across its rows while a copy on top,
 * in a second colour, thickens the other way. Where they cross, the colours mix.
 * The copy gets no underlay, so the blend isn't stiffer than the plain fill.
 */
export function colourBlend(o: StitchObject, p: Project): { base: StitchObject; top: StitchObject; threads: Thread[] } {
  const r = resolveParams(o, p.fabricPreset);
  // With rows three times further apart at the open end, the two layers add up to about one
  // full layer everywhere (thinner fades would leave the middle bare).
  const fadeTo = Math.min(80, Math.max(12, Math.round(r.rowSpacing * 3)));
  // Second colour: the next thread in the design, else a new gold one.
  let threads = p.threads;
  let second = p.threads.find((t) => t.id !== o.thread)?.id;
  if (!second) {
    const res = ensureThread(p.threads, '#D4A43A', 'Gold');
    threads = res.threads;
    second = res.id;
  }
  // The two layers move together.
  const group = o.group ?? newId('g');
  const base: StitchObject = { ...o, group, params: { ...o.params, fadeTo, fadeReverse: false } };
  const top: StitchObject = {
    ...o,
    id: newId('o'),
    name: `${o.name} blend`,
    thread: second,
    group,
    locked: false,
    kept: undefined,
    params: { ...o.params, fadeTo, fadeReverse: true },
    advanced: { ...o.advanced, underlay: 'none' },
  };
  return { base, top, threads };
}
