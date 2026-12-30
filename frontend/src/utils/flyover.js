// src/utils/flyover.js: turns a lap file (scripts/update_laps.py) into 3D shapes. No three.js here.
export const TRACK_WIDTH = 12;

/**
 * Metres, centred on the track, y up. North stays away from the camera, so the
 * track is not mirrored: x -> x, height -> y, north -> -z.
 */
export function toScene(points) {
  const mid = (i) => (Math.min(...points.map((p) => p[i])) + Math.max(...points.map((p) => p[i]))) / 2;
  const [cx, cy] = [mid(0), mid(1)];
  return points.map(([x, y, z]) => [(x - cx) / 10, z / 10, -(y - cy) / 10]);
}

/** Point `at` (in samples, may be a fraction) on a smooth closed curve through all points. */
export function pointAt(path, at) {
  const n = path.length;
  const i = Math.floor(at);
  const f = at - i;
  const [a, b, c, d] = [-1, 0, 1, 2].map((k) => path[(((i + k) % n) + n) % n]);
  return [0, 1, 2].map((k) => 0.5 * ((2 * b[k]) + (c[k] - a[k]) * f + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * f * f + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * f ** 3));
}

/** Evenly dense cross-sections of the road: centre, left and right direction, and how tight the corner is. */
export function sections(path, perSample = 4) {
  const count = path.length * perSample;
  const centre = Array.from({ length: count }, (_, i) => pointAt(path, i / perSample));
  return centre.map((p, i) => {
    const before = centre[(i - 1 + count) % count];
    const after = centre[(i + 1) % count];
    const [dx, dz] = [after[0] - before[0], after[2] - before[2]];
    const length = Math.hypot(dx, dz) || 1;
    const far = [centre[(i - 6 + count) % count], centre[(i + 6) % count]];
    const turn = Math.atan2(far[1][2] - p[2], far[1][0] - p[0]) - Math.atan2(p[2] - far[0][2], p[0] - far[0][0]);
    const bend = Math.atan2(Math.sin(turn), Math.cos(turn)); // positive: right-hand corner
    const run = Math.hypot(far[1][0] - far[0][0], far[1][2] - far[0][2]) || 1;
    return { p, side: [-dz / length, dx / length], curve: (2 * bend) / run };
  });
}

/** True where the road is a bridge over another part of the track (Suzuka). */
export function bridges(rings) {
  const n = rings.length;
  const above = rings.map(({ p }, i) => rings.some((o, j) => {
    const apart = Math.min(Math.abs(i - j), n - Math.abs(i - j));
    return apart > 60 && p[1] - o.p[1] > 2.5 && Math.hypot(p[0] - o.p[0], p[2] - o.p[2]) < TRACK_WIDTH / 2;
  }));
  // A little longer on both sides, so the road below fits through
  return above.map((_, i) => [-4, -3, -2, -1, 0, 1, 2, 3, 4].some((k) => above[(i + k + n) % n]));
}

/** A closed strip between two offsets from the centre line, as triangles. */
export function strip(rings, from, to, lift = 0) {
  const positions = new Float32Array(rings.length * 6);
  const index = [];
  rings.forEach(({ p, side }, i) => {
    [from, to].forEach((o, k) => {
      const offset = typeof o === 'function' ? o(i) : o;
      positions.set([p[0] + side[0] * offset, p[1] + lift, p[2] + side[1] * offset], i * 6 + k * 3);
    });
    const [a, b] = [i * 2, ((i + 1) % rings.length) * 2];
    index.push(a, b, a + 1, a + 1, b, b + 1);
  });
  return { positions, index };
}

/** The values at a moment of the lap, for the display. */
export function telemetryAt(points, at) {
  const p = points[Math.min(Math.floor(at), points.length - 1)];
  const next = points[Math.min(Math.floor(at) + 1, points.length - 1)];
  if (p[3] === null) return null;
  const f = at - Math.floor(at);
  return { speed: Math.round(p[3] + (next[3] - p[3]) * f), throttle: p[4], brake: p[5] === 1, gear: p[6] };
}

export const clock = (seconds) => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(3).padStart(6, '0')}`;
