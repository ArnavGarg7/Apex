import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { formatLapTime } from '../src/utils/formatLap.js';
import { lapChartAt, predictionAt, timingAt } from '../src/utils/replay.js';

const folder = new URL('../public/data/replays/', import.meta.url);
const files = readdirSync(folder).filter((f) => f !== 'index.json');

test('every lap of every replay can be shown', () => {
  assert.ok(files.length > 0);
  for (const file of files) {
    const replay = JSON.parse(readFileSync(new URL(file, folder)));
    for (let lap = 1; lap <= replay.total_laps; lap += 1) {
      const rows = timingAt(replay, lap);
      assert.equal(rows[0].gap_to_leader, 0, `${file} lap ${lap}: leader`);
      const gaps = rows.map((r) => r.gap_to_leader).filter((g) => typeof g === 'number');
      assert.deepEqual(gaps, [...gaps].sort((a, b) => a - b), `${file} lap ${lap}: order`);
      const running = rows.find((r) => !r.out && r.position > 3);
      const prediction = predictionAt(replay, running.driver_number, running.laps_done);
      if (prediction) assert.ok(prediction.optimal_pit_lap > running.laps_done || running.laps_done >= replay.total_laps, `${file} lap ${lap}`);
    }
    assert.ok(Object.keys(lapChartAt(replay, replay.total_laps)).length > 10);
  }
});

test('lap times', () => {
  assert.equal(formatLapTime(97.011), '1:37.011');
  assert.equal(formatLapTime(59.9996), '1:00.000');
  assert.equal(formatLapTime('1:37.011'), '1:37.011');
  assert.equal(formatLapTime(null), '--:--.---');
});
