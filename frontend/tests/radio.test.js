import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import test from 'node:test';
import { MOODS, clipsAt, moodCounts } from '../src/utils/radio.js';

const read = (path) => JSON.parse(readFileSync(new URL(`../public/data/${path}`, import.meta.url)));

test('clips appear on their lap, newest first', () => {
  const clips = [{ driver: 1, lap: 3 }, { driver: 4, lap: 5 }, { driver: 1, lap: 9 }];
  assert.deepEqual(clipsAt(clips, 5).map((c) => c.lap), [5, 3]);
  assert.deepEqual(clipsAt(clips, 9, 1).map((c) => c.lap), [9, 3]);
});

test('moods are counted, clips without one are not', () => {
  const counts = moodCounts([{ mood: 'happy' }, { mood: 'angry' }, { mood: 'angry' }, {}]);
  assert.deepEqual(counts.map((c) => c.count), [1, 0, 0, 0, 2]);
  assert.equal(moodCounts([{}])[0].share, 0);
});

test('every shipped clip belongs to a lap of its race', () => {
  for (const { file, total_laps } of read('replays/index.json')) {
    const path = `radio/${file}`; // missing until the GitHub job has fetched it
    const { clips } = existsSync(new URL(`../public/data/${path}`, import.meta.url)) ? read(path) : { clips: [] };
    for (const c of clips) {
      assert.ok(Number.isInteger(c.driver));
      assert.ok(c.lap >= 1 && c.lap <= total_laps);
      assert.match(c.url, /^https:\/\/livetiming\.formula1\.com\/.+\.mp3$/);
      assert.ok(c.mood === undefined || MOODS[c.mood]);
    }
  }
});
