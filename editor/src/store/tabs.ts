import { create } from 'zustand';
import type { Project } from '../model/types';
import { saveProject } from '../storage/db';

/**
 * Design tabs: several designs stay open at once, like documents in a desktop program.
 * The list of open tabs is kept in localStorage so it survives a reload; each tab's undo
 * history is kept in memory for the session, so switching tabs does not lose it.
 */
export type Tab = { id: string; name: string };

const KEY = 'studio.tabs.v1';
export const MAX_TABS = 12;

function loadTabs(): Tab[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(raw) ? raw.filter((t) => t && typeof t.id === 'string').map((t) => ({ id: t.id, name: String(t.name ?? '') })) : [];
  } catch {
    return [];
  }
}

function store(tabs: Tab[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(tabs));
  } catch {
    /* storage may be unavailable (private mode); tabs then last for this visit only */
  }
}

type TabsState = {
  tabs: Tab[];
  /** Adds the design as a tab (after the current one), or renames it if it is open already. */
  open(tab: Tab, after?: string): void;
  /** Removes the tab and returns the id to show next, or null when none is left. */
  close(id: string, current?: string): string | null;
  /** Drops tabs whose design no longer exists. */
  keepOnly(ids: Set<string>): void;
};

export const useTabs = create<TabsState>((set, get) => ({
  tabs: loadTabs(),
  open(tab, after) {
    const tabs = get().tabs;
    const at = tabs.findIndex((t) => t.id === tab.id);
    let next: Tab[];
    if (at >= 0) {
      if (tabs[at].name === tab.name) return;
      next = tabs.map((t, i) => (i === at ? tab : t));
    } else {
      const pos = after ? tabs.findIndex((t) => t.id === after) + 1 : tabs.length;
      next = [...tabs.slice(0, pos || tabs.length), tab, ...tabs.slice(pos || tabs.length)];
      // Past the limit, the oldest tab that is not the new one closes.
      while (next.length > MAX_TABS) next.splice(next.findIndex((t) => t.id !== tab.id), 1);
    }
    store(next);
    set({ tabs: next });
  },
  close(id, current) {
    const tabs = get().tabs;
    const at = tabs.findIndex((t) => t.id === id);
    if (at < 0) return current ?? null;
    const next = tabs.filter((t) => t.id !== id);
    store(next);
    set({ tabs: next });
    forgetHistory(id);
    if (id !== current) return current ?? null;
    return (next[at] ?? next[at - 1])?.id ?? null;
  },
  keepOnly(ids) {
    const next = get().tabs.filter((t) => ids.has(t.id));
    if (next.length === get().tabs.length) return;
    store(next);
    set({ tabs: next });
  },
}));

/** Undo and redo steps of designs that are open in a tab but not on screen. */
const histories = new Map<string, { past: Project[]; future: Project[] }>();

export function stashHistory(id: string, past: Project[], future: Project[]) {
  histories.set(id, { past, future });
}

export function takeHistory(id: string): { past: Project[]; future: Project[] } | undefined {
  const h = histories.get(id);
  histories.delete(id);
  return h;
}

export function forgetHistory(id: string) {
  histories.delete(id);
}

/** Saves the design now, so a tab switch never waits for the autosave delay. */
export async function saveNow(project: Project | null) {
  if (project) await saveProject(project).catch(() => undefined);
}
