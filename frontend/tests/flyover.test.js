import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { ALL_CIRCUITS } from '../src/utils/circuitList.js';
import { bridges, clock, pointAt, sections, strip, telemetryAt, toScene } from '../src/utils/flyover.js';

const folder = new URL('../public/data/laps/', import.meta.url);
const laps = Object.fromEntries(readdirSync(folder).map((f) => [f.replace('.json', ''), JSON.parse(readFileSync(new URL(f, folder)))]));
const length = (path) => path.reduce((sum, p, i) => sum + Math.hypot(...p.map((v, k) => v - path[(i + 1) % path.length][k])), 0);

test('every circuit has a lap file', () => {
  assert.deepEqual(ALL_CIRCUITS.map((c) => c.id).filter((id) => !laps[id]), []);
});

test('track lengths and climbs are real', () => {
  const official = { spa: 7004, monaco: 3337, silverstone: 5891, monza: 5793, japan: 5807, sepang: 5543 };
  for (const [id, metres] of Object.entries(official)) {
    const measured = length(toScene(laps[id].points));
    assert.ok(Math.abs(measured - metres) < metres * 0.025, `${id}: ${measured}`);
  }
  const climb = (id) => Math.max(...toScene(laps[id].points).map((p) => p[1]));
  assert.ok(climb('spa') > 90 && climb('spa') < 115 && climb('qatar') < 10);
});

test('the car never jumps, and moves as fast as the display says', () => {
  for (const [id, lap] of Object.entries(laps)) {
    if (lap.lap_time) {
      const path = toScene(lap.points);
      const errors = path.slice(1).map((p, i) => Math.abs(Math.hypot(p[0] - path[i][0], p[2] - path[i][2]) * 5 * 3.6 - (lap.points[i][3] + lap.points[i + 1][3]) / 2));
      assert.ok(errors.reduce((a, b) => a + b) / errors.length < 8, `${id} stutters`);
      assert.ok(Math.hypot(...pointAt(path, path.length - 0.001).map((v, k) => v - path[0][k])) < 1, `${id} does not close`);
    }
  }
});

test('only Suzuka has a bridge', () => {
  const with_ = Object.keys(laps).filter((id) => bridges(sections(toScene(laps[id].points))).some(Boolean));
  assert.deepEqual(with_, ['japan']);
});

test('shapes and display values', () => {
  const rings = sections(toScene(laps.spa.points));
  const road = strip(rings, -6, 6);
  assert.equal(road.index.length, rings.length * 6);
  assert.ok(road.positions.every(Number.isFinite));
  assert.equal(telemetryAt(laps.portimao.points, 3), null);
  const t = telemetryAt(laps.spa.points, 10.5);
  assert.ok(t.speed > 40 && t.speed < 360 && t.gear >= 1 && t.gear <= 8);
  assert.equal(clock(104.361), '1:44.361');
});
