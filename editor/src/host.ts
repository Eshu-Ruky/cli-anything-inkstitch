/**
 * The editor inside another page of the same site (an <iframe>), e.g. next to a 3D product.
 * The page can open a design here, and a finished design goes back to be put on the product.
 * Both sides talk with `postMessage`, only within their own address:
 *
 *   editor → page  {editor: 'ready'}                 it is open and can take a design
 *   page → editor  {editor: 'open', ...OpenRequest}  open this design (or picture, SVG, lettering)
 *   editor → page  {editor: 'opened', ref, id}       done; `id` is the design's own id
 *   editor → page  {editor: 'open-failed', ref, message}
 *   editor → page  {editor: 'place', ...Placed}      put this on the product
 *   page → editor  {editor: 'save', ...SaveRequest}  make a machine file of a placed design
 *   editor → page  {editor: 'saved', ref, file, fileName}   (file is a Blob)
 *   editor → page  {editor: 'save-failed', ref, message}
 *   page → editor  {editor: 'sew', ref, project}     sew a placed design with the site's Ink/Stitch
 *   editor → page  {editor: 'sewing', ref, stage}    what it is doing (SewStage in site.ts), several times
 *   editor → page  {editor: 'sewn', ref, ...Sewn}    the real stitches, as they come in a machine file
 *   editor → page  {editor: 'sew-failed', ref, message}
 *
 * The places to choose from are the site's (`place` in its profile, see brand.ts). Without them,
 * or when the editor is not inside a page, nothing here shows.
 */
import { SITE, type SiteProfile } from './brand';
import { importSvg } from './importers/svg';
import { fitGeometry } from './model/fit';
import { createProject, ensureThread, newId, normalizeHex, parseProjectJson } from './model/project';
import { objectsBounds } from './model/transform';
import { CMD, type FileFormat, type Project, type StitchObject, type StitchPlan, type Thread } from './model/types';
import { HOOPS } from './presets';
import { designImage } from './render/stitchRender';
import { underneathStitches } from './render/underneath';
import type { EngineStitches, SewStage } from './site';

export type Look = 'flat' | 'puff';

export interface OpenRequest {
  /** Sent back with the answer. */
  ref?: string;
  name?: string;
  /**
   * The new design's own id, so asking again opens the same one. A design already saved under it
   * in this browser is opened as it is, instead of what comes with the request.
   */
  id?: string;
  /**
   * A design made here before (its project JSON). Its saved copy in this browser wins, as it may
   * be newer. Lettering in it without outlines is set from its text settings.
   */
  project?: unknown;
  /** Shapes to turn into stitches. */
  svg?: string;
  /** A picture to trace, as a data URL. */
  picture?: string;
  /** Lettering to start with. */
  text?: { content: string; font?: string; weight?: number; color?: string; arc?: number; thickness?: number };
  /** How wide the design is on the product, in mm. */
  widthMm?: number;
  /** Where it goes and how it looks there, as first choice when it is put back. */
  place?: string;
  look?: Look;
}

export interface SaveRequest {
  ref?: string;
  project: unknown;
  format: FileFormat;
  name?: string;
}

export interface Placed {
  place: string;
  look: Look;
  name: string;
  /** The editable design, to open again later. */
  project: Project;
  /** The sewn design on a see-through background (PNG data URL), and its size. */
  picture: string;
  widthMm: number;
  heightMm: number;
  /** Every thread run that shows, in sewing order, in mm from the top-left of the picture. */
  stitches: { color: string; finish: string; runs: [number, number][][] }[];
  stitchCount: number;
}

/** A placed design as Ink/Stitch sews it: the same measures as `Placed`, of its own stitches. */
export type Sewn = Pick<Placed, 'picture' | 'widthMm' | 'heightMm' | 'stitches' | 'stitchCount'>;

/** What a place button may offer: the site's places, when the editor is inside one of its pages. */
export function places(site: SiteProfile = SITE, win: Window = window): NonNullable<SiteProfile['place']> | null {
  return win.parent !== win && site.place?.spots?.length ? site.place : null;
}

const send = (message: Record<string, unknown>) => window.parent.postMessage(message, window.location.origin);

/** First choices for a design the page opened, by design id. */
type Wish = { place?: string; look?: Look; widthMm?: number };
const wishes = new Map<string, Wish>();
export const wishFor = (id: string | undefined) => (id ? wishes.get(id) : undefined);
export const setWish = (id: string | undefined, w: Wish) => void (id && wishes.set(id, w));

/**
 * The runs of a plan that show, by colour, in mm from the point (x0, y0). Moves without thread split
 * them, and so do stitches that later ones cover: a page that draws every thread round and raised
 * would let the underlay shine through.
 */
export function threadRuns(project: Project, plan: StitchPlan, x0: number, y0: number): Placed['stitches'] {
  const under = underneathStitches(plan);
  const block = (i: number) => {
    const t = project.threads.find((x) => x.id === plan.colorBlocks[i]);
    return { color: t?.hex ?? '#888888', finish: t?.finish ?? 'rayon', runs: [] as [number, number][][] };
  };
  const out = [block(0)];
  let run: [number, number][] = [];
  const at = (i: number): [number, number] => [(plan.xs[i] - x0) / 10, (plan.ys[i] - y0) / 10];
  const close = () => {
    if (run.length > 1) out[out.length - 1].runs.push(run);
    run = [];
  };
  for (let i = 0; i < plan.cmds.length; i++) {
    const c = plan.cmds[i];
    if (c === CMD.STITCH && !under[i]) {
      if (!run.length && i > 0) run.push(at(i - 1));
      run.push(at(i));
    } else {
      close();
      if (c === CMD.COLOR_CHANGE) out.push(block(out.length));
    }
  }
  close();
  return out.filter((b) => b.runs.length);
}

function measured(project: Project, plan: StitchPlan, img: { url: string; wMm: number; hMm: number }): Sewn {
  const pad = 10; // designImage leaves 1 mm around the stitches
  return {
    picture: img.url,
    widthMm: img.wMm,
    heightMm: img.hMm,
    stitches: threadRuns(project, plan, plan.bounds!.minX - pad, plan.bounds!.minY - pad),
    stitchCount: plan.stitchCount,
  };
}

/** A plan of the engine's stitches, for drawing: its colours in sewing order, moves between the runs. */
export function enginePlan(project: Project, sewn: EngineStitches): { project: Project; plan: StitchPlan } {
  const xs: number[] = [], ys: number[] = [], cmds: number[] = [], obj: number[] = [];
  const threads: Thread[] = [];
  const objects: StitchObject[] = [];
  let stitchCount = 0;
  const bounds = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  const add = (x: number, y: number, c: number) => { xs.push(x); ys.push(y); cmds.push(c); obj.push(objects.length - 1); };
  for (const b of sewn.blocks) {
    const hex = normalizeHex(b.color);
    const own = project.threads.find((t) => t.hex.toLowerCase() === hex.toLowerCase());
    if (threads.length) add(xs[xs.length - 1], ys[ys.length - 1], CMD.COLOR_CHANGE);
    const id = `e${threads.length + 1}`;
    threads.push({ name: hex, chartCode: null, ...own, id, hex });
    objects.push({ id, name: id, type: 'stitches', thread: id, visible: true, locked: false, geometry: { kind: 'stitches', data: [] }, params: {}, advanced: {} });
    for (const run of b.runs) {
      for (let i = 0; i + 1 < run.length; i += 2) {
        const [x, y] = [run[i], run[i + 1]];
        add(x, y, i ? CMD.STITCH : CMD.JUMP);
        if (i) stitchCount++;
        bounds.minX = Math.min(bounds.minX, x);
        bounds.maxX = Math.max(bounds.maxX, x);
        bounds.minY = Math.min(bounds.minY, y);
        bounds.maxY = Math.max(bounds.maxY, y);
      }
    }
  }
  if (!stitchCount) throw new Error('Ink/Stitch found nothing to sew in this design.');
  const count = (c: number) => cmds.filter((x) => x === c).length;
  const plan: StitchPlan = {
    xs: Int32Array.from(xs, Math.round), ys: Int32Array.from(ys, Math.round), cmds: Uint8Array.from(cmds), obj: Int32Array.from(obj),
    colorBlocks: threads.map((t) => t.id), objectStats: [], bounds, stitchCount,
    jumps: count(CMD.JUMP), trims: 0, colorChanges: count(CMD.COLOR_CHANGE), stops: 0,
  };
  return { project: { ...project, threads, objects }, plan };
}

/** A design the page holds, sewn by the site's engine. */
export async function sewForPage(json: unknown, onStage: (s: SewStage) => void): Promise<Sewn> {
  const [{ engineDesign }, { generatePlan }, { sewOnSite }] = await Promise.all([
    import('./export/engineDesign'),
    import('./engine/plan'),
    import('./site'),
  ]);
  const project = await openProject(json);
  const drawn = generatePlan(project);
  if (!drawn.stitchCount) throw new Error('There is nothing sewn in this design.');
  const { project: made, plan } = enginePlan(project, await sewOnSite(engineDesign(project, drawn), onStage));
  const img = designImage(made, plan, 12);
  if (!img) throw new Error('The stitches could not be drawn.');
  return measured(made, plan, img);
}

/** Send the design to the page around the editor. */
export function placeDesign(project: Project, plan: StitchPlan, place: string, look: Look): void {
  const img = designImage(project, plan, 12);
  if (!img || !plan.bounds) throw new Error('There is nothing sewn to place yet.');
  const { backdrop: _picture, ...design } = project;
  const placed: Placed = { place, look, name: project.name, project: design, ...measured(project, plan, img) };
  setWish(project.id, { place, look });
  send({ editor: 'place', ...placed });
}

/**
 * A picture traced to SVG has shades of each of its colours, and every one would be a thread to
 * change to. Shades nobody can tell apart on a cap become the thread of the largest shape.
 */
export function fewerThreads(threads: Thread[], objects: StitchObject[]): { threads: Thread[]; objects: StitchObject[] } {
  const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const near = (a: Thread, b: Thread) => Math.hypot(...rgb(a.hex).map((v, i) => v - rgb(b.hex)[i])) < 36;
  const size = new Map<string, number>();
  for (const o of objects) {
    const b = objectsBounds([o]);
    if (b) size.set(o.thread, (size.get(o.thread) ?? 0) + (b.maxX - b.minX) * (b.maxY - b.minY));
  }
  const kept: Thread[] = [];
  const to = new Map<string, string>();
  for (const t of [...threads].sort((a, b) => (size.get(b.id) ?? 0) - (size.get(a.id) ?? 0))) {
    const like = kept.find((k) => near(k, t));
    if (!like) kept.push(t);
    to.set(t.id, (like ?? t).id);
  }
  return { threads: threads.filter((t) => kept.includes(t)), objects: objects.map((o) => ({ ...o, thread: to.get(o.thread) ?? o.thread })) };
}

/** A project sent by the page, with its lettering set where only the text came. */
async function openProject(json: unknown, id?: string): Promise<Project> {
  const p = parseProjectJson(JSON.stringify(json));
  const objects = [];
  for (const o of p.objects) {
    if (!o.text || o.geometry) {
      objects.push(o);
      continue;
    }
    const { layoutText, loadSpecFont } = await import('./importers/lettering');
    objects.push({ ...o, geometry: layoutText(await loadSpecFont(o.text), o.text) });
  }
  return { ...p, objects, id: id ?? p.id ?? newId('p') };
}

/** A machine file of a design the page holds, made as the Export window makes it. */
export async function machineFile(req: SaveRequest): Promise<{ file: Blob; fileName: string }> {
  const [{ encodeFormat }, { engineDesign }, { generatePlan }, { exportToSite }] = await Promise.all([
    import('./export/export'),
    import('./export/engineDesign'),
    import('./engine/plan'),
    import('./site'),
  ]);
  const project = await openProject(req.project);
  const plan = generatePlan(project);
  if (!plan.stitchCount) throw new Error('There is nothing sewn in this design.');
  const saved = await exportToSite(encodeFormat('VP3', project, plan), null, req.name?.trim() || project.name, req.format, {
    project: engineDesign(project, plan),
    hus: req.format === 'HUS' ? encodeFormat('HUS', project, plan) : undefined,
  });
  if ('page' in saved) throw new Error('This site gives its files on a page of their own.');
  return saved;
}

/** The design a request asks for; `traceSource` is a picture to open in the tracer. */
export async function designFor(req: OpenRequest): Promise<{ project: Project; traceSource?: string }> {
  if (req.project) {
    return { project: await openProject(req.project, req.id) };
  }
  const width = Math.max(10, Math.min(300, req.widthMm ?? 100)) * 10;
  const hoop = HOOPS.find((h) => h.cap && h.width >= width) ?? HOOPS.find((h) => h.cap)!;
  const base = { ...createProject({ name: req.name?.trim() || 'Untitled design', machine: 'commercial', hoop, fabric: 'cap-structured' }), id: req.id ?? newId('p') };
  if (req.svg) {
    const res = importSvg(req.svg, { hoop, threads: [], fit: 0.9 });
    const { threads, objects } = fewerThreads(res.threads, res.objects);
    return { project: { ...base, threads, objects: fitGeometry(objects, width, hoop.height * 0.95) } };
  }
  if (req.text?.content.trim()) {
    const { defaultTextSpec, layoutText, loadSpecFont, makeTextObject } = await import('./importers/lettering');
    const t = req.text;
    const { threads, id } = ensureThread([], normalizeHex(t.color ?? '#ffffff'));
    const spec = { ...defaultTextSpec(0, 0, t.content), ...(t.font ? { font: t.font, weight: t.weight } : {}), arc: t.arc ?? 0, thickness: t.thickness ?? 0, height: 150 };
    let font;
    try {
      font = await loadSpecFont(spec);
    } catch {
      spec.font = defaultTextSpec(0, 0).font; // the font list can't be reached: start with a built-in one
      delete spec.weight;
      font = await loadSpecFont(spec);
    }
    // Set the letter height so the word comes out as wide as asked, but not too tall for the frame.
    const b = objectsBounds([makeTextObject(spec, layoutText(font, spec), id)]);
    if (b) spec.height = Math.max(50, Math.round(spec.height * Math.min(width / (b.maxX - b.minX), (hoop.height * 0.8) / (b.maxY - b.minY))));
    const first = objectsBounds([makeTextObject(spec, layoutText(font, spec), id)]);
    if (first) Object.assign(spec, { x: -Math.round((first.minX + first.maxX) / 2), y: -Math.round((first.minY + first.maxY) / 2) });
    const o = makeTextObject(spec, layoutText(font, spec), id);
    if (req.look === 'puff') o.params = { ...o.params, puff: true };
    return { project: { ...base, threads, objects: [o] } };
  }
  return { project: base, traceSource: req.picture };
}

/** Listen for designs from the page around the editor. Returns a function that stops. */
export function listenToHost(open: (d: { project: Project; traceSource?: string }) => Promise<string>, win: Window = window): () => void {
  if (win.parent === win) return () => {};
  const onMessage = (e: MessageEvent) => {
    if (e.origin !== win.location.origin || e.source !== win.parent) return;
    if (e.data?.editor === 'save') {
      const save = e.data as SaveRequest;
      void machineFile(save)
        .then((f) => send({ editor: 'saved', ref: save.ref, file: f.file, fileName: f.fileName }))
        .catch((err: unknown) => send({ editor: 'save-failed', ref: save.ref, message: err instanceof Error ? err.message : String(err) }));
      return;
    }
    if (e.data?.editor === 'sew') {
      const { ref, project } = e.data as { ref?: string; project: unknown };
      void sewForPage(project, (stage) => send({ editor: 'sewing', ref, stage }))
        .then((sewn) => send({ editor: 'sewn', ref, ...sewn }))
        .catch((err: unknown) => send({ editor: 'sew-failed', ref, message: err instanceof Error ? err.message : String(err) }));
      return;
    }
    if (e.data?.editor !== 'open') return;
    const req = e.data as OpenRequest;
    void designFor(req)
      .then(async (d) => {
        setWish(d.project.id, { place: req.place, look: req.look, widthMm: req.widthMm });
        const id = await open(d);
        send({ editor: 'opened', ref: req.ref, id });
      })
      .catch((err: unknown) => send({ editor: 'open-failed', ref: req.ref, message: err instanceof Error ? err.message : String(err) }));
  };
  win.addEventListener('message', onMessage);
  send({ editor: 'ready' });
  return () => win.removeEventListener('message', onMessage);
}

