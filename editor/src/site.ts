/**
 * The editor's link to the site it runs on, and that site's API.
 *
 * Ruky's rule (2026-12-21): uploading art and editing it are free; saving a
 * machine file is paid, and the first one is free. So:
 * - uploaded artwork goes to our Ink/Stitch engine (POST /api/digitize) and the
 *   engine's stitches open here for free (GET /api/jobs/{id}/studio-file);
 * - saving a machine file sends the design to POST /api/studio/export and the
 *   customer finishes on the site's preview page (free claim or checkout).
 *
 * The studio is served from the site (same origin), so it shares the site's
 * guest token, which ties these jobs to the customer when they sign in.
 */

import { SITE } from './brand';
import type { EngineDesign } from './export/engineDesign';

const SESSION_KEY = 'dm_session_token';

type SiteConfig = { apiUrl: string; everythingFree: boolean };
let config: Promise<SiteConfig> | null = null;

/**
 * The API address, from the site (/studio-config). In local dev, VITE_API_URL or localhost:8000.
 * everythingFree is the site's testing switch (shared/pricing.json): every export is free.
 */
export function siteConfig(): Promise<SiteConfig> {
  if (SITE.api) return Promise.resolve({ apiUrl: SITE.api.replace(/\/$/, ''), everythingFree: false });
  config ??= fetch('/studio-config', { cache: 'no-store' })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((c: { apiUrl?: string; everythingFree?: boolean }) => ({
      apiUrl: String(c.apiUrl || '').replace(/\/$/, ''),
      everythingFree: Boolean(c.everythingFree),
    }))
    .catch(() => ({ apiUrl: String(import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, ''), everythingFree: false }));
  return config;
}

/** The site's guest token (lib/session-token.ts there), made the same way when missing. */
export function sessionToken(): string {
  let token: string | null = null;
  try {
    token = localStorage.getItem(SESSION_KEY);
    if (!token) {
      token = `guest-${crypto.randomUUID()}`;
      localStorage.setItem(SESSION_KEY, token);
    }
  } catch {
    token ??= `guest-${crypto.randomUUID()}`;
  }
  document.cookie = `${SESSION_KEY}=${token}; Path=/; Max-Age=31536000; SameSite=Lax${location.protocol === 'https:' ? '; Secure' : ''}`;
  return token;
}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  const { apiUrl } = await siteConfig();
  let res: Response;
  try {
    res = await fetch(`${apiUrl}${path}`, { ...init, headers: { 'X-Session-Token': sessionToken(), ...(init.headers || {}) } });
  } catch {
    throw new Error("We couldn't reach our server. Please check your connection and try again.");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Something went wrong. Please try again.');
  }
  return res;
}

export type EngineJob = {
  id: string;
  status: string;
  error_message?: string | null;
  stitch_metadata?: { color_stops?: { color?: string | null }[] } | null;
};

/** Send artwork to our engine. Size in mm; the engine keeps the picture's proportions inside it. */
export async function startEngineJob(file: File, widthMm: number, heightMm: number): Promise<string> {
  const form = new FormData();
  form.set('mode', 'standard');
  form.set('output_format', 'pes');
  form.set('target_width_mm', String(Math.round(widthMm * 10) / 10));
  form.set('target_height_mm', String(Math.round(heightMm * 10) / 10));
  form.set('session_token', sessionToken());
  form.set('artwork', file);
  const res = await call('/api/digitize', { method: 'POST', body: form });
  return ((await res.json()) as { job_id: string }).job_id;
}

export async function getEngineJob(id: string): Promise<EngineJob> {
  return (await call(`/api/jobs/${encodeURIComponent(id)}`)).json();
}

/** Wait for the engine. Calls onTick with the seconds so far. Throws the engine's message on failure. */
export async function waitForEngine(id: string, onTick: (seconds: number) => void, signal: { cancelled: boolean }): Promise<EngineJob> {
  const started = Date.now();
  for (;;) {
    if (signal.cancelled) throw new Error('cancelled');
    const job = await getEngineJob(id);
    if (job.status === 'preview_ready') return job;
    if (job.status === 'failed') throw new Error(job.error_message || 'Our engine could not digitize this picture.');
    onTick(Math.round((Date.now() - started) / 1000));
    if (Date.now() - started > 15 * 60_000) throw new Error('This is taking too long. Please try again in a few minutes.');
    await new Promise((r) => setTimeout(r, 2500));
  }
}

/** The engine's stitches for a finished job, as a stitch file the studio can open. */
export async function engineStitchFile(id: string, baseName: string): Promise<File> {
  const res = await call(`/api/jobs/${encodeURIComponent(id)}/studio-file`);
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '')?.[1] || 'design.pes';
  const ext = name.includes('.') ? name.slice(name.lastIndexOf('.')) : '.pes';
  return new File([await res.arrayBuffer()], `${baseName}${ext}`, { type: 'application/octet-stream' });
}

/** Extra files for the site's export: HUS (the site has no HUS writer) and the hoopings of a split design. */
export interface SiteExportExtras {
  /**
   * The design itself, for the site's stitch engine to make the final stitches from. The stitch
   * files sent with it are the same design as the editor sews it; a site uses those if its engine can't.
   */
  project?: EngineDesign;
  hus?: Uint8Array;
  /** Each hooping as VP3, in sewing order. */
  hoopings?: Uint8Array[];
  /** The same hoopings as HUS (only for a HUS export). */
  hoopingsHus?: Uint8Array[];
  hoopingProjects?: EngineDesign[];
  /** Team names: the design once per name (VP3), with each name. */
  team?: { name: string; vp3: Uint8Array; hus?: Uint8Array; project?: EngineDesign }[];
}

const designBlob = (d: EngineDesign) => new Blob([JSON.stringify(d)], { type: 'application/json' });
const stitchBlob = (b: Uint8Array) => new Blob([b as BlobPart], { type: 'application/octet-stream' });

/** What a site answers: a page to go on to, or the finished file itself. */
export type Saved = { page: string } | { file: Blob; fileName: string };

/** Hand the design to the site for saving. */
export async function exportToSite(vp3: Uint8Array, picture: Blob | null, name: string, format: string, extras: SiteExportExtras = {}): Promise<Saved> {
  const form = new FormData();
  // VP3 carries the real thread colours (the studio's PES keeps only Brother chart colours).
  form.set('design', stitchBlob(vp3), 'design.vp3');
  if (picture) form.set('preview', picture, 'preview.png');
  if (extras.project) form.set('project', designBlob(extras.project), 'design.tatami.json');
  if (extras.hus) form.set('hus', stitchBlob(extras.hus), 'design.hus');
  extras.hoopings?.forEach((h, i) => form.append('hooping', stitchBlob(h), `hooping-${i + 1}.vp3`));
  extras.hoopingsHus?.forEach((h, i) => form.append('hooping_hus', stitchBlob(h), `hooping-${i + 1}.hus`));
  extras.hoopingProjects?.forEach((d, i) => form.append('hooping_project', designBlob(d), `hooping-${i + 1}.tatami.json`));
  extras.team?.forEach((t, i) => {
    if (t.project) form.append('team_project', designBlob(t.project), `name-${i + 1}.tatami.json`);
    form.append('team', stitchBlob(t.vp3), `name-${i + 1}.vp3`);
    form.append('team_name', t.name);
    if (t.hus) form.append('team_hus', stitchBlob(t.hus), `name-${i + 1}.hus`);
  });
  form.set('name', name);
  form.set('output_format', format.toLowerCase());
  form.set('session_token', sessionToken());
  const res = await call('/api/studio/export', { method: 'POST', body: form });
  const fileName = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '')?.[1];
  if (fileName) return { file: await res.blob(), fileName };
  const { job_id } = (await res.json()) as { job_id: string };
  return { page: `/preview/${encodeURIComponent(job_id)}` };
}

/** What the site's engine is doing: 'shapes' (reading the design), 'sewing', 'checking'. */
export type SewStage = 'shapes' | 'sewing' | 'checking';

/** The engine's stitches in 0.1 mm, by colour. Each run is one stretch of thread: [x, y, x, y, …]. */
export interface EngineStitches {
  blocks: { color: string; runs: number[][] }[];
}

/**
 * The design sewn by the site's Ink/Stitch, to show before anything is saved. The site answers
 * POST /api/studio/sew with one JSON object per line while it works: {"stage": ...} and at last
 * {"sewn": {"blocks": ...}} or {"error": ...}.
 */
export async function sewOnSite(project: EngineDesign, onStage: (s: SewStage) => void): Promise<EngineStitches> {
  const form = new FormData();
  form.set('project', designBlob(project), 'design.tatami.json');
  const res = await call('/api/studio/sew', { method: 'POST', body: form });
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let rest = '';
  for (;;) {
    const { done, value } = await reader.read();
    const lines = (rest + (value ?? '')).split('\n');
    rest = done ? '' : lines.pop()!;
    for (const line of lines.filter((l) => l.trim())) {
      const m = JSON.parse(line) as { stage?: SewStage; sewn?: EngineStitches; error?: string };
      if (m.error) throw new Error(m.error);
      if (m.stage) onStage(m.stage);
      if (m.sewn) return m.sewn;
    }
    if (done) throw new Error('The connection to Ink/Stitch was lost.');
  }
}
