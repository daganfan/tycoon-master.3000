import { describe, expect, it } from 'vitest';
import { dayParams, lerpHour, wrapHour } from '../../src/world/timeOfDay';

describe('time of day', () => {
  it('noon is bright, midnight is dark with mood lights on', () => {
    const noon = dayParams(13);
    const night = dayParams(1);
    expect(noon.day).toBe(1);
    expect(noon.mood).toBe(0);
    expect(night.day).toBe(0);
    expect(night.mood).toBe(1);
    expect(night.lampIntensity).toBeGreaterThan(noon.lampIntensity);
    expect(noon.sunIntensity).toBeGreaterThan(night.sunIntensity);
  });
  it('is continuous and bounded across the day', () => {
    let prev = dayParams(0);
    for (let h = 0.1; h <= 24; h += 0.1) {
      const p = dayParams(h);
      expect(Math.abs(p.sunIntensity - prev.sunIntensity)).toBeLessThan(0.7);
      expect(p.day).toBeGreaterThanOrEqual(0);
      expect(p.day).toBeLessThanOrEqual(1);
      prev = p;
    }
  });
  it('dusk glow peaks around sunset and sunrise', () => {
    expect(dayParams(19).dusk).toBeGreaterThan(0.8);
    expect(dayParams(7).dusk).toBeGreaterThan(0.8);
    expect(dayParams(13).dusk).toBeLessThan(0.05);
  });
  it('wraps hours and interpolates through midnight', () => {
    expect(wrapHour(25)).toBe(1);
    expect(wrapHour(-1)).toBe(23);
    expect(lerpHour(23, 1, 0.5)).toBeCloseTo(0);
    expect(lerpHour(10, 14, 0.5)).toBeCloseTo(12);
  });
});
