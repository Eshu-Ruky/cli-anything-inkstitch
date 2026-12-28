import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { beforeAll, describe, expect, it } from 'vitest';
import { generatePlan } from '../engine/plan';
import { LETTERING_FONTS, loadFont } from '../importers/lettering';
import { patchEdge } from '../model/arrange';
import { cutworkObjects } from '../model/cutwork';
import { createProject } from '../model/project';
import { createFromTemplate, TEMPLATES } from '../model/templates';
import { CMD, type ObjectParams, type Project, type StitchObject, type StitchType } from '../model/types';
import { engineDesign } from './engineDesign';

beforeAll(async () => {
  for (const f of LETTERING_FONTS) {
    await loadFont(f.id, async () => {
      const buf = readFileSync(resolve(__dirname, '../../public/lettering', f.file));
      return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) as ArrayBuffer;
    });
  }
});

const square = (x: number, y: number, s: number) => ({ kind: 'polygon' as const, points: [[x, y], [x + s, y], [x + s, y + s], [x, y + s]] as [number, number][] });

function project(...objects: [StitchType, StitchObject['geometry'], ObjectParams?][]): Project {
  const p = createProject({ name: 'Kinds', machine: 'brother', hoop: { id: '130x180', width: 1300, height: 1800 }, fabric: 'cotton-twill' });
  return {
    ...p,
    threads: [{ id: 't', name: 'Red', hex: '#c02020', chartCode: null }],
    objects: objects.map(([type, geometry, params], i) => ({
      id: `o${i + 1}`, name: `Part ${i + 1}`, type, thread: 't', visible: true, locked: false, geometry, params: params ?? {}, advanced: {},
    })),
  };
}

/** The same bytes every run: ids and times replaced. */
function steady(p: Project): string {
  const d = engineDesign(p, generatePlan(p));
  const ids = new Map<string, string>();
  const name = (id: string, prefix: string) => ids.get(id) ?? (ids.set(id, `${prefix}${ids.size + 1}`), ids.get(id)!);
  d.threads = d.threads.map((t) => ({ ...t, id: name(t.id, 't') }));
  d.objects = d.objects.map((o) => ({ ...o, id: name(o.id, 'o'), thread: name(o.thread, 't'), ...(o.group ? { group: name(o.group, 'g') } : {}) }));
  d.id = 'design';
  return `${JSON.stringify(d)}\n`;
}

/**
 * These files are what the CLI's own tests read (tests/test_design_import.py): when the design
 * format changes here, they change too, and the engine side is tested against the new ones.
 * Update them with `npx vitest run src/export/engineDesign.test.ts -u`.
 */
describe('design files for the engine', () => {
  const file = (name: string) => resolve(__dirname, '../../../tests/fixtures/editor', `${name}.tatami.json`);
  for (const t of TEMPLATES) {
    it(`template ${t.id}`, async () => {
      await expect(steady(await createFromTemplate(t.id))).toMatchFileSnapshot(file(t.id));
    });
  }
  it('stitches the engine has no equal for', async () => {
    const line = { kind: 'polyline' as const, points: [[-500, 600], [500, 600]] as [number, number][] };
    const p = project(
      ['tatami', square(-500, -600, 300), { fillPattern: 'motif' }],
      ['tatami', square(-100, -600, 300), { texture: 'diamond' }],
      ['applique', square(-500, -200, 300)],
      ['run', line, { runStyle: 'chain' }],
      ['tatami', square(-100, -200, 300)],
    );
    await expect(steady(p)).toMatchFileSnapshot(file('own-stitches'));
  });
  it('patch stitches: merrow edge, honeycomb, rope', async () => {
    const line = (y: number) => ({ kind: 'polyline' as const, points: [[-500, y], [500, y]] as [number, number][] });
    const p = project(
      ['tatami', square(-500, -600, 300)],
      ['tatami', square(-100, -600, 300), { fillPattern: 'hexagon' }],
      ['run', line(100), { runStyle: 'rope2' }],
      ['run', line(200), { runStyle: 'rope3', styleWidth: 30 }],
    );
    p.objects.splice(1, 0, ...patchEdge([p.objects[0]], 35, 't'));
    await expect(steady(p)).toMatchFileSnapshot(file('patch-stitches'));
  });
  it('open stitches: trapunto, ripple, French knots, cut lines', async () => {
    const p = project(
      ['tatami', square(-500, -600, 300), { trapunto: true }],
      ['tatami', square(-100, -600, 300), { fillPattern: 'ripple' }],
      ['tatami', square(-500, -200, 300), { fillPattern: 'knots' }],
      ['run', { kind: 'polyline', points: [[-100, 0], [200, 0]] }, { runStyle: 'knot' }],
    );
    const cut = cutworkObjects([project(['tatami', square(-500, 200, 300)]).objects[0]], p.threads, 2);
    p.objects.push(...cut.objects);
    p.threads = cut.threads;
    await expect(steady(p)).toMatchFileSnapshot(file('open-stitches'));
  });
});

describe('engineDesign', () => {
  it('gives each object exactly its own needle points', () => {
    const p = project(['run', { kind: 'polyline', points: [[0, 0], [300, 0]] }], ['tatami', square(-300, -300, 200)]);
    const plan = generatePlan(p);
    const d = engineDesign(p, plan);
    d.objects.forEach((o, i) => {
      const n = o.sewn!.data.filter((v, k) => k % 3 === 2 && v === CMD.STITCH).length;
      expect(n).toBe(plan.objectStats[i].stitches);
    });
  });
  it('leaves out the picture behind the design and parts that do not sew', () => {
    const p = { ...project(['run', { kind: 'polyline', points: [[0, 0], [300, 0]] }], ['tatami', square(-9000, -9000, 18000)]), backdrop: { dataUrl: 'data:image/png;base64,AAAA' } as never };
    const d = engineDesign(p, generatePlan(p));
    expect(JSON.stringify(d)).not.toContain('data:image');
    expect(d.objects.map((o) => o.visible)).toEqual([true, false]);
  });
});
