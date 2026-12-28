import { describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import { importSvg } from '../importers/svg';
import { HOOPS } from '../presets';
import { colorBlocks, createProject } from './project';
import { jumpCost, shortestOrder } from './sequence';
import type { Project } from './types';

function design(svgBody: string): Project {
  const p = createProject({ name: 't', machine: 'brother', hoop: HOOPS[1], fabric: 'cotton-twill' });
  const res = importSvg(`<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">${svgBody}</svg>`, { hoop: p.hoop, threads: p.threads });
  return { ...p, threads: res.threads, objects: res.objects };
}

/** Dots of one colour scattered in a jumbled order. */
function scattered(): Project {
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  let body = '';
  for (let i = 0; i < 14; i++) body += `<ellipse cx="${10 + rnd() * 80}" cy="${10 + rnd() * 80}" rx="${2 + rnd() * 3}" ry="${2 + rnd() * 3}" fill="#c33"/>`;
  return design(body);
}

describe('shortestOrder', () => {
  it('cuts the jumps between scattered objects of one colour', () => {
    const p = scattered();
    const next = shortestOrder(p);
    expect(next).toHaveLength(p.objects.length);
    const before = jumpCost(generatePlan(p));
    const after = jumpCost(generatePlan({ ...p, objects: next }));
    expect(after.length).toBeLessThan(before.length * 0.7);
  });

  it('keeps the colours in their order', () => {
    const p = design(
      '<circle cx="10" cy="10" r="4" fill="#c33"/><circle cx="90" cy="90" r="4" fill="#c33"/><circle cx="12" cy="88" r="4" fill="#36c"/><circle cx="88" cy="12" r="4" fill="#36c"/><circle cx="50" cy="50" r="4" fill="#3a3"/>',
    );
    const before = colorBlocks(p).map((b) => b.thread.id);
    const after = colorBlocks({ ...p, objects: shortestOrder(p) }).map((b) => b.thread.id);
    expect(after).toEqual(before);
  });

  it('keeps overlapping objects of the same colour in their order', () => {
    // A detail on top of a fill (same colour), then a far dot: the detail must stay after the fill.
    const p = design(
      '<rect x="10" y="10" width="30" height="30" fill="#c33"/><circle cx="80" cy="80" r="4" fill="#c33"/><circle cx="25" cy="25" r="5" fill="#c33"/><circle cx="12" cy="85" r="4" fill="#c33"/>',
    );
    const ids = shortestOrder(p).map((o) => o.id);
    expect(ids.indexOf(p.objects[0].id)).toBeLessThan(ids.indexOf(p.objects[2].id));
  });

  it('leaves an order that is already short alone', () => {
    const p = design('<circle cx="10" cy="10" r="4" fill="#c33"/><circle cx="20" cy="10" r="4" fill="#c33"/><circle cx="30" cy="10" r="4" fill="#c33"/>');
    expect(shortestOrder(p)).toBe(p.objects);
  });
});
