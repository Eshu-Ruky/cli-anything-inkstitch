import { describe, expect, it } from 'vitest';
import { FABRIC_ADVICE, FABRICS } from '.';

describe('fabric advice', () => {
  it('every fabric preset says which stabilizer, needle and topping to use', () => {
    for (const f of FABRICS) {
      const a = FABRIC_ADVICE[f.id];
      expect(a, f.id).toBeDefined();
      expect(a.stabilizer.length).toBeGreaterThan(3);
      expect(a.needle).toMatch(/\d+\/\d+/);
      expect(a.topping.length).toBeGreaterThan(2);
    }
  });
});
