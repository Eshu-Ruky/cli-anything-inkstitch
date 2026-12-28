import { beforeEach, describe, expect, it } from 'vitest';
import { MAX_TABS, stashHistory, takeHistory, useTabs } from './tabs';

describe('design tabs', () => {
  beforeEach(() => {
    localStorage.clear();
    useTabs.setState({ tabs: [] });
  });

  it('opens a tab after the current one and renames an open tab in place', () => {
    const t = useTabs.getState();
    t.open({ id: 'a', name: 'A' });
    t.open({ id: 'c', name: 'C' });
    t.open({ id: 'b', name: 'B' }, 'a');
    t.open({ id: 'a', name: 'A2' });
    expect(useTabs.getState().tabs).toEqual([{ id: 'a', name: 'A2' }, { id: 'b', name: 'B' }, { id: 'c', name: 'C' }]);
    expect(JSON.parse(localStorage.getItem('studio.tabs.v1')!)).toHaveLength(3);
  });

  it('closing the shown tab moves to its right-hand neighbour, then the left, then none', () => {
    const t = useTabs.getState();
    for (const id of ['a', 'b', 'c']) t.open({ id, name: id });
    expect(useTabs.getState().close('b', 'b')).toBe('c');
    expect(useTabs.getState().close('c', 'c')).toBe('a');
    expect(useTabs.getState().close('x', 'a')).toBe('a');
    expect(useTabs.getState().close('a', 'a')).toBeNull();
  });

  it('closing another tab keeps the shown one', () => {
    const t = useTabs.getState();
    for (const id of ['a', 'b']) t.open({ id, name: id });
    expect(useTabs.getState().close('a', 'b')).toBe('b');
  });

  it(`keeps at most ${MAX_TABS} tabs, dropping the oldest`, () => {
    const t = useTabs.getState();
    for (let i = 0; i <= MAX_TABS; i++) t.open({ id: `d${i}`, name: '' });
    const ids = useTabs.getState().tabs.map((x) => x.id);
    expect(ids).toHaveLength(MAX_TABS);
    expect(ids).not.toContain('d0');
    expect(ids).toContain(`d${MAX_TABS}`);
  });

  it('forgets tabs of deleted designs', () => {
    const t = useTabs.getState();
    for (const id of ['a', 'b']) t.open({ id, name: id });
    t.keepOnly(new Set(['b']));
    expect(useTabs.getState().tabs.map((x) => x.id)).toEqual(['b']);
  });

  it('hands back a stashed undo history once', () => {
    stashHistory('a', [], []);
    expect(takeHistory('a')).toEqual({ past: [], future: [] });
    expect(takeHistory('a')).toBeUndefined();
  });
});
