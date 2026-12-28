import { beforeEach, describe, expect, it } from 'vitest';
import { importMyThreads, loadMyThreads, toggleMyThread } from './myThreads';

describe('my threads', () => {
  beforeEach(() => localStorage.clear());

  it('adds and removes one thread', () => {
    const t = { chart: 'madeira', code: '1000', hex: '#28292A', name: 'Black' };
    expect(toggleMyThread(t)).toHaveLength(1);
    expect(toggleMyThread(t)).toHaveLength(0);
  });

  it('imports thread numbers from a CSV, skipping unknown ones and repeats', () => {
    const r = importMyThreads('number,name\n1000,Black\n1001,White\n99999,Nope\n1000', 'madeira');
    expect(r.added).toBe(2);
    expect(r.unknown).toEqual(['99999']);
    expect(loadMyThreads().map((t) => t.code)).toEqual(['1000', '1001']);
  });
});
