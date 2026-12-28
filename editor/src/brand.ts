/**
 * Which site this copy runs on. The same built editor serves every site; each site gives its own
 * name, logo, colours and wording in `site.js`, written next to index.html by
 * `cli-anything-inkstitch editor install --site`. Without that file (local work, tests) the
 * neutral values below are used.
 *
 * The credit is not part of a site's settings: it stays the same everywhere.
 */
export interface SiteProfile {
  /** The site's name, e.g. in the top bar and page titles. */
  name?: string;
  /** What the site calls the editor. */
  product?: string;
  /** The site's address, for the contact card. */
  url?: string;
  /** The mark in the top bar, as SVG markup with a viewBox. */
  logo?: string;
  /** Colours and other design tokens, e.g. {"--sb-accent": "#D14000"} (styles/tokens.css lists them). */
  theme?: Record<string, string>;
  /** The site's API address. Without it the editor asks the site (`/studio-config`). */
  api?: string;
  /** false = the site's engine takes no artwork, so pictures open in the editor's own tracer. */
  upload?: boolean;
  /** 'here' = saving gives the file in the editor instead of going on to a page of the site. */
  download?: 'page' | 'here';
  /** Put a design on the site's product: the button's words and the places (see host.ts). */
  place?: { label: string; spots: { id: string; label: string }[] };
  /** What saving costs and where a design goes, in the site's words. */
  notes?: { home?: string; saving?: string; tour?: string; tourChip?: string; about?: string };
}

declare global {
  // eslint-disable-next-line no-var
  var EDITOR_SITE: SiteProfile | undefined;
}

export const SITE: SiteProfile = globalThis.EDITOR_SITE ?? {};

export const BRAND_NAME = SITE.name ?? 'Embroidery Editor';
export const PRODUCT_NAME = SITE.product ?? 'Design Studio';
export const BRAND_SITE = SITE.url ?? null;
export const BRAND_LOGO = SITE.logo ?? null;
export const BASED_ON = 'tatami.ninja by Anam Ahmed';

/** Put the site's colours on the page (custom properties only). */
export function applyTheme(theme: Record<string, string> | undefined = SITE.theme, el: HTMLElement = document.documentElement) {
  for (const [name, value] of Object.entries(theme ?? {})) if (name.startsWith('--')) el.style.setProperty(name, value);
}
