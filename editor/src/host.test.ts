import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { generatePlan } from './engine/plan';
import { designFor, enginePlan, fewerThreads, listenToHost, places, threadRuns } from './host';
import { objectsBounds } from './model/transform';
import { CMD, type Project } from './model/types';
import { underneathStitches } from './render/underneath';

vi.mock('./render/stitchRender', () => ({ designImage: () => ({ url: 'data:image/png;base64,AA==', wMm: 40, hMm: 40 }) }));

const SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><rect x="10" y="10" width="80" height="20" fill="#c8282e"/></svg>';
const size = (p: Project) => {
  const b = objectsBounds(p.objects)!;
  return [b.maxX - b.minX, b.maxY - b.minY, b.minX + b.maxX, b.minY + b.maxY];
};

/** A window inside another page: what it hears, and what it sends. */
function framed() {
  const heard: ((e: unknown) => void)[] = [];
  const sent: Record<string, unknown>[] = [];
  const parent = { postMessage: (m: Record<string, unknown>) => sent.push(m) };
  const win = { parent, location: { origin: 'https://site.test' }, addEventListener: (_: string, f: (e: unknown) => void) => heard.push(f), removeEventListener: () => heard.pop() } as unknown as Window;
  vi.stubGlobal('window', Object.assign(Object.create(window), { parent, location: { origin: 'https://site.test' } }));
  return { win, parent, sent, say: (data: unknown, origin = 'https://site.test', source: unknown = parent) => heard.forEach((f) => f({ data, origin, source })) };
}
afterEach(() => vi.unstubAllGlobals());

describe('inside a page of the site', () => {
  const place = { label: 'Put on cap', spots: [{ id: 'front', label: 'Front' }] };

  it('offers the places only there, and only when the site has them', () => {
    const alone = {} as { parent?: unknown };
    alone.parent = alone;
    expect(places({ place }, alone as Window)).toBeNull();
    expect(places({}, framed().win)).toBeNull();
    expect(places({ place }, framed().win)).toBe(place);
  });

  it('opens what its page sends and answers; other senders are ignored', async () => {
    const f = framed();
    const opened: string[] = [];
    listenToHost(async (d) => (opened.push(d.project.name), d.project.id!), f.win);
    expect(f.sent).toEqual([{ editor: 'ready' }]);
    f.say({ editor: 'open', ref: '1', name: 'Crest', svg: SVG }, 'https://other.test');
    f.say({ editor: 'open', ref: '2', name: 'Crest', svg: SVG }, 'https://site.test', {});
    f.say({ editor: 'open', ref: '3', name: 'Crest', svg: SVG });
    await vi.waitFor(() => expect(f.sent).toHaveLength(2));
    expect(opened).toEqual(['Crest']);
    expect(f.sent[1]).toMatchObject({ editor: 'opened', ref: '3' });
  });

  it('says why when a design cannot be opened', async () => {
    const f = framed();
    listenToHost(async (d) => d.project.id!, f.win);
    f.say({ editor: 'open', ref: 'x', svg: '<svg xmlns="http://www.w3.org/2000/svg"/>' });
    await vi.waitFor(() => expect(f.sent).toHaveLength(2));
    expect(f.sent[1]).toMatchObject({ editor: 'open-failed', ref: 'x', message: 'No shapes found in this SVG.' });
  });
});

describe('machine files for a page', () => {
  it('sends the design to the site and hands the file to the page', async () => {
    const f = framed();
    const asked: { url: string; form: FormData }[] = [];
    vi.stubGlobal('fetch', async (url: string, init: { body: FormData }) => {
      if (String(url).includes('studio-config')) return { ok: true, json: async () => ({ apiUrl: 'https://api.test' }) };
      asked.push({ url, form: init.body });
      return { ok: true, headers: new Headers({ 'content-disposition': 'attachment; filename="crest.dst"' }), blob: async () => new Blob(['x']) };
    });
    listenToHost(async (d) => d.project.id!, f.win);
    const { project } = await designFor({ svg: SVG, name: 'Crest' });
    f.say({ editor: 'save', ref: 's', project, format: 'DST', name: 'Crest' });
    await vi.waitFor(() => expect(f.sent).toHaveLength(2));
    expect(f.sent[1]).toMatchObject({ editor: 'saved', ref: 's', fileName: 'crest.dst' });
    expect(asked[0].url).toMatch(/\/api\/studio\/export$/);
    expect(asked[0].form.get('output_format')).toBe('dst');
    expect(asked[0].form.get('project')).toBeTruthy();
    f.say({ editor: 'save', ref: 'e', project: { ...project, objects: [] }, format: 'DST' });
    await vi.waitFor(() => expect(f.sent[2]).toMatchObject({ editor: 'save-failed', ref: 'e', message: 'There is nothing sewn in this design.' }));
  });
});

describe('designs a page asks for', () => {
  it('uses the id it is given, and keeps every setting of a project', async () => {
    const { project } = await designFor({ svg: SVG, id: 'cap-1' });
    expect(project.id).toBe('cap-1');
    const sent = { ...project, trimAbove: 50, removeHidden: true, hoopTurned: true, basting: true };
    expect((await designFor({ project: sent })).project).toMatchObject({ id: 'cap-1', trimAbove: 50, removeHidden: true, hoopTurned: true, basting: true });
    expect((await designFor({ project: sent, id: 'cap-2' })).project.id).toBe('cap-2');
  });

  it('sews the shades of a traced picture with one thread', async () => {
    const shades = SVG.replace('</svg>', '<rect x="20" y="12" width="9" height="9" fill="#c0303a"/><rect x="40" y="12" width="9" height="9" fill="#102030"/></svg>');
    const { project } = await designFor({ svg: shades });
    expect(project.threads.map((t) => t.hex)).toEqual(['#C8282E', '#102030']);
    expect(project.objects.map((o) => o.thread)).toEqual([project.threads[0].id, project.threads[0].id, project.threads[1].id]);
    expect(fewerThreads(project.threads, project.objects)).toEqual({ threads: project.threads, objects: project.objects });
  });

  it('sets lettering that comes with its text only', async () => {
    const { project } = await designFor({ svg: SVG });
    vi.stubGlobal('fetch', async (url: string) => new Response(readFileSync(`public${url}`)));
    const text = { content: 'HI', font: 'geist', height: 150, spacing: 0, arc: 0, x: 0, y: 0 };
    const o = { ...project.objects[0], id: 't', type: 'satin', text, geometry: undefined };
    const made = (await designFor({ project: { ...project, objects: [o] } })).project;
    expect(size(made)[1]).toBeGreaterThan(130);
    expect(size(made)[1]).toBeLessThan(170);
  });

  it('an SVG comes out as wide as asked, centered, in a cap frame', async () => {
    const { project } = await designFor({ svg: SVG, widthMm: 70, name: 'Crest' });
    const [w, h, x, y] = size(project);
    expect(w).toBeCloseTo(700, -1);
    expect(h).toBeCloseTo(175, -1);
    expect(Math.abs(x) + Math.abs(y)).toBeLessThan(4);
    expect(project.hoop.id).toBe('cap-130x60');
  });

  it('a tall SVG stays inside the frame', async () => {
    const { project } = await designFor({ svg: SVG.replace('width="80" height="20"', 'width="20" height="35"'), widthMm: 100 });
    expect(size(project)[1]).toBeLessThanOrEqual(570);
  });

  it('a picture goes to the tracer, a design made here opens as it was', async () => {
    expect(await designFor({ picture: 'data:image/png;base64,AA==' })).toMatchObject({ traceSource: 'data:image/png;base64,AA==', project: { objects: [] } });
    const { project } = await designFor({ svg: SVG });
    const again = await designFor({ project: JSON.parse(JSON.stringify(project)) });
    expect(again.project.id).toBe(project.id);
    expect(again.project.objects).toEqual(project.objects);
  });
});

it('thread runs hold every stitch that shows once, by colour, in mm from the corner', async () => {
  const { project } = await designFor({ svg: SVG, widthMm: 40 });
  project.threads[0].finish = 'metallic';
  const plan = generatePlan(project);
  const runs = threadRuns(project, plan, plan.bounds!.minX, plan.bounds!.minY);
  expect(runs).toHaveLength(1);
  expect(runs[0].finish).toBe('metallic');
  const pts = runs[0].runs.flat();
  expect(Math.min(...pts.map((p) => p[0]))).toBeCloseTo(0, 1);
  expect(Math.max(...pts.map((p) => p[0]))).toBeCloseTo((plan.bounds!.maxX - plan.bounds!.minX) / 10, 1);
  // Every run starts with the point the needle came from.
  const covered = underneathStitches(plan).reduce((n, u, i) => n + (u && plan.cmds[i] === CMD.STITCH ? 1 : 0), 0);
  expect(covered).toBeGreaterThan(0); // the underlay
  expect(runs[0].runs.reduce((n, r) => n + r.length - 1, 0)).toBe(plan.stitchCount - covered);
});

describe('a design sewn by the site for its page', () => {
  const lines = (...parts: string[]) => new ReadableStream({ start: (c) => (parts.forEach((p) => c.enqueue(new TextEncoder().encode(p))), c.close()) });
  const site = (body: () => ReadableStream) => vi.stubGlobal('fetch', async (url: string) =>
    String(url).includes('studio-config') ? { ok: true, json: async () => ({ apiUrl: 'https://api.test' }) } : { ok: true, body: body() });
  const sewn = { blocks: [{ color: '#c8282e', runs: [[0, 0, 100, 0, 100, 4], [200, 0, 300, 0]] }, { color: '#0000ff', runs: [[0, 50, 100, 50]] }] };

  it('tells what the engine is doing, then hands over its stitches', async () => {
    const f = framed();
    const all = `{"stage":"shapes"}\n{"stage":"sewing"}\n${JSON.stringify({ sewn })}\n`;
    site(() => lines(all.slice(0, 30), all.slice(30, 90), all.slice(90))); // cut anywhere, as a network does
    listenToHost(async (d) => d.project.id!, f.win);
    const { project } = await designFor({ svg: SVG, name: 'Crest' });
    f.say({ editor: 'sew', ref: 'w', project });
    await vi.waitFor(() => expect(f.sent).toHaveLength(4));
    expect(f.sent.slice(1, 3)).toEqual([{ editor: 'sewing', ref: 'w', stage: 'shapes' }, { editor: 'sewing', ref: 'w', stage: 'sewing' }]);
    expect(f.sent[3]).toMatchObject({ editor: 'sewn', ref: 'w', stitchCount: 4 });
    expect((f.sent[3].stitches as { color: string; runs: unknown[] }[]).map((b) => [b.color.toLowerCase(), b.runs])).toEqual([
      ['#c8282e', [[[1, 1], [11, 1], [11, 1.4]], [[21, 1], [31, 1]]]],
      ['#0000ff', [[[1, 6], [11, 6]]]],
    ]);
  });

  it('says so when the engine cannot, or the connection ends', async () => {
    const f = framed();
    const { project } = await designFor({ svg: SVG, name: 'Crest' });
    listenToHost(async (d) => d.project.id!, f.win);
    site(() => lines('{"error":"No."}\n'));
    f.say({ editor: 'sew', ref: 'a', project });
    await vi.waitFor(() => expect(f.sent[1]).toMatchObject({ editor: 'sew-failed', ref: 'a', message: 'No.' }));
    site(() => lines('{"stage":"sewing"}\n'));
    f.say({ editor: 'sew', ref: 'b', project });
    await vi.waitFor(() => expect(f.sent[3]).toMatchObject({ editor: 'sew-failed', ref: 'b' }));
  });

  it('keeps the finish of a thread it knows', async () => {
    const { project } = await designFor({ svg: SVG });
    const shiny = { ...project, threads: project.threads.map((t) => ({ ...t, finish: 'metallic' as const })) };
    expect(enginePlan(shiny, sewn).project.threads.map((t) => t.finish)).toEqual(['metallic', undefined]);
  });
});
