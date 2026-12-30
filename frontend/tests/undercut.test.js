import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { gapSeconds, simulateUndercut } from '../src/utils/undercut.js';

const model = JSON.parse(readFileSync(new URL('../src/data/undercutModel.json', import.meta.url)));
const car = (code, position, gap, tyreAge) => ({ driver_code: code, position, gap_to_leader: gap, tyre_age: tyreAge });

test('reads gaps from live data and replays', () => {
  assert.equal(gapSeconds(car('NOR', 1, 'LAP 23', 5)), 0);
  assert.equal(gapSeconds(car('VER', 2, '+1.234', 5)), 1.234);
  assert.equal(gapSeconds(car('VER', 2, 1.234, 5)), 1.234);
  for (const text of ['1 LAP', '1L', 'OUT', '', undefined]) assert.equal(gapSeconds(car('BOT', 20, text, 5)), null);
});

test('matches the Python model', () => {
  const r = simulateUndercut(model, car('VER', 2, 2, 14), car('NOR', 1, 0, 19), 2);
  const c = model.coefficients;
  assert.ok(Math.abs(r.margin - (model.intercept + 2 * c.gap + 2 * c.response + 20 * c.defender_age + 15 * c.attacker_age)) < 1e-9);
});

test('behaves like a real undercut', () => {
  const chance = (gap, rivalAge, response) => simulateUndercut(model, car('VER', 2, gap, 15), car('NOR', 1, 0, rivalAge), response).chance;
  assert.ok(chance(1, 15, 2) > chance(4, 15, 2), 'a smaller gap helps');
  assert.ok(chance(2, 25, 2) > chance(2, 15, 2), 'older rival tyres help');
  assert.ok(chance(2, 15, 5) > chance(2, 15, 1), 'a slow answer helps');
});

test('explains when an undercut makes no sense', () => {
  assert.match(simulateUndercut(model, car('NOR', 1, 0, 9), car('VER', 2, 2, 9), 1).error, /already ahead/);
  assert.match(simulateUndercut(model, car('VER', 2, 20, 9), car('NOR', 1, 0, 9), 1).error, /under 6s/);
  assert.match(simulateUndercut(model, car('BOT', 20, '1 LAP', 9), car('NOR', 1, 0, 9), 1).error, /lead lap/);
});
