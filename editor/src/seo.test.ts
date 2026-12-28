import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

// The studio is a public page of mydigitizestudio.com (served at /studio), so it may be indexed.
// The site's own robots.txt applies; the studio must not ship one that hides it.
const root = resolve(__dirname, '..');
const html = readFileSync(resolve(root, 'index.html'), 'utf8');
const doc = new DOMParser().parseFromString(html, 'text/html');
const meta = (sel: string) => doc.querySelector(sel)?.getAttribute('content') ?? null;

describe('studio page head', () => {
  it('has our title and a description', () => {
    expect(doc.title).toMatch(/My Digitize Studio/);
    expect(meta('meta[name="description"]')?.length ?? 0).toBeGreaterThan(40);
  });
  it('does not hide itself from search engines', () => {
    expect(doc.querySelector('meta[name="robots"]')).toBeNull();
    expect(existsSync(resolve(root, 'public/robots.txt'))).toBe(false);
  });
  it('does not point anywhere outside the site', () => {
    expect(doc.querySelector('link[rel="canonical"]')).toBeNull();
    expect(html).not.toMatch(/tatami\.ninja/);
  });
});
