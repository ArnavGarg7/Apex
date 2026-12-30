import assert from 'node:assert/strict';
import test from 'node:test';
import { loadReplayIndex, mergeIndexes } from '../src/utils/replayFiles.js';
import { readReplayLink, replayLink } from '../src/utils/replayLink.js';

const races = [{ file: '2026-22.json', season: 2026, round: 22, total_laps: 57 }, { file: '2026-23.json', season: 2026, round: 23, total_laps: 58 }];

test('a link opens the same moment again', () => {
  const link = replayLink({ file: '2026-22.json', lap: 34, driver: 'VER', tab: 'strategy' });
  assert.equal(link, '/replay?race=2026-22&lap=34&driver=VER&tab=strategy');
  assert.deepEqual(readReplayLink(link.split('?')[1], races), { race: races[0], lap: 34, driver: 'VER', tab: 'strategy' });
});

test('broken links still open something sensible', () => {
  const opened = readReplayLink('race=1999-01&lap=900&tab=nonsense', races);
  assert.deepEqual(opened, { race: races[1], lap: 58, driver: null, tab: 'timing' });
  assert.equal(readReplayLink('lap=-4', races).lap, 1);
});

test('new races from GitHub join the ones shipped with the site', () => {
  const merged = mergeIndexes(races, [{ file: '2027-01.json', season: 2027, round: 1 }, { file: '2026-22.json', season: 2026, round: 22 }]);
  assert.deepEqual(merged.map((r) => r.file), ['2026-22.json', '2026-23.json', '2027-01.json']);
  assert.equal(merged[2].remote, true);
  assert.equal(merged[0].remote, undefined);
});

test('a slow GitHub does not hold up the replays', async (t) => {
  t.mock.method(globalThis, 'fetch', (url, options) => (url.startsWith('/')
    ? Promise.resolve({ ok: true, json: async () => races })
    : new Promise((_, reject) => { options.signal.addEventListener('abort', () => reject(new Error('aborted'))); })));
  assert.deepEqual(await loadReplayIndex(), races);
});
