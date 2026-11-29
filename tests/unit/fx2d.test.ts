import { describe, expect, it } from 'vitest';
import { arcPoint, coinCount } from '@/world/fx2d';

describe('fx2d', () => {
  it('arc starts at a, ends at b and bows above both', () => {
    const a = { x: 0, y: 500 };
    const b = { x: 300, y: 40 };
    expect(arcPoint(a, b, 0)).toEqual(a);
    expect(arcPoint(a, b, 1)).toEqual(b);
    expect(arcPoint(a, b, 0.5).y).toBeLessThan(270) // above the straight-line midpoint;
  });
  it('coin count is clamped 3..8', () => {
    expect(coinCount(0)).toBe(3);
    expect(coinCount(1e12)).toBe(8);
  });
});
