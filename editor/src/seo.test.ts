import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

// The editor is a public page of each site it runs on, so it may be indexed.
// The site's own robots.txt applies; the studio must not ship one that hides it.
const root = resolve(__dirname, '..');
const html = readFileSync(resolve(root, 'index.html'), 'utf8');
const doc = new DOMParser().parseFromString(html, 'text/html');
const meta = (sel: string) => doc.querySelector(sel)?.getAttribute('content') ?? null;

describe('studio page head', () => {
  it('leaves the title and description to the site', () => {
    expect(doc.title).toBe('%EDITOR_TITLE%');
    expect(meta('meta[name="description"]')).toBe('%EDITOR_DESCRIPTION%');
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
