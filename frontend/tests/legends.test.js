import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { career, comparison, duels, findDriver, searchDrivers, seasons } from '../src/utils/legends.js';

const { races, drivers } = JSON.parse(readFileSync(new URL('../public/data/legends.json', import.meta.url)));
const get = (id) => findDriver(drivers, id);

test('finished careers match the official records', () => {
  const records = {
    'ayrton-senna': [161, 41, 80, 65, 19, 3], 'michael-schumacher': [306, 91, 155, 68, 77, 7],
    'jim-clark': [72, 25, 32, 33, 28, 2], 'juan-manuel-fangio': [51, 24, 35, 29, 23, 5],
  };
  for (const [id, expected] of Object.entries(records)) {
    const c = career(get(id), races);
    assert.deepEqual([c.starts, c.wins, c.podiums, c.poles, c.fastest, c.titles], expected, id);
  }
});

test('every race has a winner and one pole position', () => {
  const all = drivers.map((d) => career(d, races));
  assert.ok(Math.abs(all.reduce((n, c) => n + c.poles, 0) - races.length) <= 1); // the newest race can be incomplete
  assert.ok(all.reduce((n, c) => n + c.wins, 0) >= races.length); // shared cars gave two winners
});

test('Senna and Prost were teammates for two seasons', () => {
  const { all, team } = duels(get('ayrton-senna'), get('alain-prost'));
  assert.equal(team.races, 32);
  assert.ok(all.races > team.races && all.a + all.b <= all.races);
  const back = duels(get('alain-prost'), get('ayrton-senna'));
  assert.deepEqual([back.all.a, back.all.b], [all.b, all.a]);
  assert.equal(duels(get('juan-manuel-fangio'), get('max-verstappen')).all.races, 0);
});

test('shares and seasons', () => {
  const c = career(get('juan-manuel-fangio'), races);
  const wins = comparison(c, c, 'rates').find((r) => r.label === 'Races won');
  assert.equal(wins.format(wins.a), '47.1%');
  assert.deepEqual(seasons(get('ayrton-senna'), races).map((s) => s.place).slice(0, 5), [9, 4, 4, 3, 1]);
});

test('search ignores accents and prefers well-known names', () => {
  assert.equal(searchDrivers(drivers, 'raikk')[0].id, 'kimi-raikkonen');
  assert.equal(searchDrivers(drivers, 'schum')[0].id, 'michael-schumacher');
  assert.equal(findDriver(drivers, 'nobody'), null);
});
