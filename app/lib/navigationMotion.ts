import { haversineMeters } from "@/lib/statusDerivations";

export const MAX_INTERPOLATION_JUMP_M = 500;

/**
 * Shortest signed angular difference in degrees within [-180, 180] across 0/360 wrap.
 */
export function shortestAngleDeltaDeg(fromDeg: number, toDeg: number): number {
  const diff = (((toDeg - fromDeg) % 360) + 540) % 360 - 180;
  return diff;
}

/**
 * Smoothly interpolates heading in degrees [0, 360) along the shortest angular path.
 */
export function lerpHeadingDeg(fromDeg: number, toDeg: number, t: number): number {
  const clampedT = Math.max(0, Math.min(1, t));
  const delta = shortestAngleDeltaDeg(fromDeg, toDeg);
  return (((fromDeg + delta * clampedT) % 360) + 360) % 360;
}

/**
 * Linearly interpolates between two [lon, lat] coordinates.
 */
export function lerpLngLat(
  from: readonly [number, number],
  to: readonly [number, number],
  t: number,
): [number, number] {
  const clampedT = Math.max(0, Math.min(1, t));
  return [
    from[0] + (to[0] - from[0]) * clampedT,
    from[1] + (to[1] - from[1]) * clampedT,
  ];
}

/**
 * Returns true when marker interpolation should snap instead of animating
 * (missing previous coordinate or large spatial discontinuity).
 */
export function shouldResetInterpolation(
  prev: readonly [number, number] | null,
  next: readonly [number, number] | null,
  maxJumpMeters: number = MAX_INTERPOLATION_JUMP_M,
): boolean {
  if (!prev || !next) return true;
  return haversineMeters(prev, next) > maxJumpMeters;
}
