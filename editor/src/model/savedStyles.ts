import type { AdvancedParams, ObjectParams, StitchType } from './types';
import type { CopiedStyle } from './style';

/** A named set of stitch settings kept in this browser ("Cap satin", "Towel fill"…). */
export interface SavedStyle {
  name: string;
  type: StitchType;
  params: ObjectParams;
  advanced: AdvancedParams;
}

const KEY = 'tatami.styles';

export function loadStyles(): SavedStyle[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(v) ? v.filter((x) => x && typeof x.name === 'string' && x.type) : [];
  } catch {
    return [];
  }
}

function store(list: SavedStyle[]): SavedStyle[] {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* private mode: kept for this visit only */
  }
  return list;
}

/** Save (or replace, by name) a style. Returns the new list, sorted by name. */
export function saveStyle(style: SavedStyle): SavedStyle[] {
  const name = style.name.trim().slice(0, 40);
  if (!name) return loadStyles();
  const rest = loadStyles().filter((s) => s.name.toLowerCase() !== name.toLowerCase());
  return store([...rest, { ...structuredClone(style), name }].sort((a, b) => a.name.localeCompare(b.name)));
}

export function deleteStyle(name: string): SavedStyle[] {
  return store(loadStyles().filter((s) => s.name !== name));
}

/** A saved style in the shape the paste-settings code takes. */
export function asCopied(s: SavedStyle): CopiedStyle {
  return { type: s.type, params: structuredClone(s.params), advanced: structuredClone(s.advanced), fromId: '', fromName: s.name };
}
