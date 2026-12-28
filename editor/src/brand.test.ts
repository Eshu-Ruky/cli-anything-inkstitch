import { afterEach, describe, expect, it, vi } from 'vitest';

afterEach(() => {
  globalThis.EDITOR_SITE = undefined;
  vi.resetModules();
});

describe('site profile', () => {
  it('runs without one', async () => {
    const b = await import('./brand');
    expect(b.BRAND_SITE).toBeNull();
    expect(b.BRAND_NAME).toBe('Embroidery Editor');
  });
  it('uses the site’s name and colours, and only sets design tokens', async () => {
    globalThis.EDITOR_SITE = { name: 'Thread Shop', theme: { '--sb-accent': '#0a0', color: 'red' } };
    const b = await import('./brand');
    expect(b.BRAND_NAME).toBe('Thread Shop');
    const el = document.createElement('div');
    b.applyTheme(b.SITE.theme, el);
    expect(el.style.getPropertyValue('--sb-accent')).toBe('#0a0');
    expect(el.style.color).toBe('');
  });
  it('keeps the author’s credit whatever the site says', async () => {
    globalThis.EDITOR_SITE = { name: 'Thread Shop' };
    expect((await import('./brand')).BASED_ON).toMatch(/tatami\.ninja by Anam Ahmed/);
  });
});
