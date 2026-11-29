/** Pure day/night curves (no three.js): hour of day (0..24) -> lighting parameters. */

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
export const smoothstep = (a: number, b: number, x: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};

export interface DayParams {
  /** 0 = night, 1 = full daylight. */
  day: number;
  /** 0..0.85 warm low-sun glow around sunrise and sunset. */
  dusk: number;
  /** 1 - day: drives lamps and the cool night grade. */
  night: number;
  sunIntensity: number;
  envIntensity: number;
  hemiIntensity: number;
  lampIntensity: number;
  /** Warm string lights and neon sign strength (0 by day, 1 at night). */
  mood: number;
  /** Tone-mapping exposure multiplier. */
  exposure: number;
}

/** Wrap any number into [0, 24). */
export const wrapHour = (h: number) => ((h % 24) + 24) % 24;

export function dayParams(hour: number): DayParams {
  const hr = wrapHour(hour);
  const day = smoothstep(5.5, 8, hr) * (1 - smoothstep(18, 20.5, hr));
  const dusk = Math.max(Math.exp(-((hr - 19) ** 2) / 1.2), Math.exp(-((hr - 7) ** 2) / 0.8)) * 0.85;
  const night = 1 - day;
  return {
    day,
    dusk,
    night,
    sunIntensity: 0.4 + 6 * day,
    // The baked room env carries most of the soft bounce light; the lamp stays a dim practical.
    envIntensity: 0.35 + 0.75 * day,
    hemiIntensity: 0.06 + 0.12 * day,
    lampIntensity: 0.6 + 1.0 * night,
    mood: smoothstep(0.35, 0.9, night),
    exposure: 1.1 + 0.05 * night,
  };
}

/** Shortest-way interpolation between two hours (so 23 -> 1 goes through midnight). */
export function lerpHour(from: number, to: number, t: number): number {
  const d = ((((to - from) % 24) + 36) % 24) - 12;
  return wrapHour(from + d * clamp01(t));
}
