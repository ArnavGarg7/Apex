import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { pickQuestions, score, situation, WINDOW_LAPS } from '../src/utils/game.js';

const folder = new URL('../public/data/replays/', import.meta.url);
const replays = readdirSync(folder).filter((f) => f !== 'index.json').map((f) => JSON.parse(readFileSync(new URL(f, folder))));

test('points', () => {
  const question = { lap: 30, tyre: 'HARD' };
  assert.deepEqual(score(question, { lap: 30, tyre: 'HARD' }), { lap: 5, tyre: 3, total: 8 });
  assert.equal(score(question, { lap: 28, tyre: 'SOFT' }).total, 3);
  assert.equal(score(question, { lap: 36, tyre: 'SOFT' }).total, 0);
});

test('a shared game has the same questions for everybody', () => {
  assert.deepEqual(pickQuestions(replays[2], 42), pickQuestions(replays[2], 42));
  assert.notDeepEqual(pickQuestions(replays[2], 42), pickQuestions(replays[2], 43));
});

test('every question is fair and can be shown', () => {
  let playable = 0;
  for (const replay of replays) {
    for (const seed of [1, 777, 9999]) {
      const questions = pickQuestions(replay, seed);
      if (questions.length >= 3) playable += 1;
      for (const q of questions) {
        assert.ok(q.lap > q.asked && q.lap - q.asked <= WINDOW_LAPS, 'the answer can be chosen');
        assert.ok(!replay.safety_car.includes(q.lap), 'no safety car stops');
        const now = situation(replay, q);
        assert.equal(now.row.driver_number, q.driver);
        assert.ok(now.stints.every((s) => s.start <= q.asked), 'the future stays hidden');
      }
      assert.equal(new Set(questions.map((q) => q.driver)).size, questions.length);
    }
  }
  assert.ok(playable > replays.length * 2, `only ${playable} playable games`);
});
