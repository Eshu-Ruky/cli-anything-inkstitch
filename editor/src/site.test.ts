import { afterEach, describe, expect, it, vi } from 'vitest';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  localStorage.clear();
});

function fakeFetch(routes: Record<string, unknown>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      const key = Object.keys(routes).find((k) => url.endsWith(k));
      return new Response(JSON.stringify(key ? routes[key] : {}), { status: key ? 200 : 404 });
    }),
  );
  return calls;
}

describe('site link', () => {
  it('asks the site for the API address and sends the guest token', async () => {
    const calls = fakeFetch({ '/studio-config': { apiUrl: 'https://api.test/' }, '/api/studio/export': { job_id: 'j1' } });
    const { exportToSite } = await import('./site');
    const next = await exportToSite(new Uint8Array([1, 2, 3]), null, 'Badge', 'DST');
    expect(next).toEqual({ page: '/preview/j1' });
    const post = calls.find((c) => c.url === 'https://api.test/api/studio/export')!;
    const form = post.init!.body as FormData;
    expect((form.get('design') as File).name).toBe('design.vp3');
    expect(form.get('output_format')).toBe('dst');
    expect(form.get('name')).toBe('Badge');
    const token = localStorage.getItem('dm_session_token');
    expect(token).toMatch(/^guest-/);
    expect((post.init!.headers as Record<string, string>)['X-Session-Token']).toBe(token);
  });

  it('sends the HUS file and each hooping with a split design', async () => {
    const calls = fakeFetch({ '/studio-config': { apiUrl: 'https://api.test' }, '/api/studio/export': { job_id: 'j9' } });
    const { exportToSite } = await import('./site');
    const b = new Uint8Array([1]);
    await exportToSite(b, null, 'Big', 'HUS', { hus: b, hoopings: [b, b, b], hoopingsHus: [b, b, b], project: { name: 'Big' } as never, hoopingProjects: [{}, {}, {}] as never });
    const form = calls.find((c) => c.url === 'https://api.test/api/studio/export')!.init!.body as FormData;
    expect(form.get('output_format')).toBe('hus');
    expect((form.get('hus') as File).name).toBe('design.hus');
    expect((form.getAll('hooping') as File[]).map((f) => f.name)).toEqual(['hooping-1.vp3', 'hooping-2.vp3', 'hooping-3.vp3']);
    expect(form.getAll('hooping_hus')).toHaveLength(3);
    expect((form.get('project') as File).name).toBe('design.tatami.json');
    expect(form.getAll('hooping_project')).toHaveLength(3);
  });

  it('reuses the site guest token when there is one', async () => {
    localStorage.setItem('dm_session_token', 'guest-already-here-123');
    fakeFetch({ '/studio-config': { apiUrl: 'https://api.test' }, '/api/digitize': { job_id: 'j2' } });
    const { startEngineJob } = await import('./site');
    expect(await startEngineJob(new File(['x'], 'logo.png'), 90, 60)).toBe('j2');
    expect(localStorage.getItem('dm_session_token')).toBe('guest-already-here-123');
  });

  it('shows the server message when the engine fails', async () => {
    fakeFetch({ '/studio-config': { apiUrl: 'https://api.test' }, '/api/jobs/j3': { id: 'j3', status: 'failed', error_message: 'Too faint to trace.' } });
    const { waitForEngine } = await import('./site');
    await expect(waitForEngine('j3', () => {}, { cancelled: false })).rejects.toThrow('Too faint to trace.');
  });
});
