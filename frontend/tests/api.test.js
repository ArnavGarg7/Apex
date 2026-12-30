import assert from 'node:assert/strict';
import test from 'node:test';
import { getJson } from '../src/utils/api.js';

const reply = (status, body) => ({ ok: status < 400, status, json: async () => { if (body === undefined) throw new Error('not JSON'); return body; } });

async function run(answers) {
  const statuses = [];
  let calls = 0;
  const result = await getJson('/x', {}, {
    onStatus: (s) => statuses.push(s),
    wait: async () => {},
    fetchFn: async () => { const a = answers[Math.min(calls, answers.length - 1)]; calls += 1; if (a instanceof Error) throw a; return a; },
  }).then((data) => ({ data }), (error) => ({ error }));
  return { ...result, statuses, calls };
}

test('waits for a sleeping server', async () => {
  const r = await run([new Error('no answer'), reply(503), reply(200, { hello: 1 })]);
  assert.deepEqual(r.data, { hello: 1 });
  assert.deepEqual(r.statuses, ['waking', 'waking', 'ok']);
});

test('gives up with a clear message', async () => {
  const r = await run([new Error('no answer')]);
  assert.equal(r.calls, 4);
  assert.equal(r.statuses.at(-1), 'down');
  assert.match(r.error.message, /not answering/);
  assert.equal(r.error.serverDown, true);
});

test('shows the reason our API gives, without retrying', async () => {
  const r = await run([reply(503, { detail: 'Lap data is available from 2023 onwards.' })]);
  assert.equal(r.calls, 1);
  assert.equal(r.error.message, 'Lap data is available from 2023 onwards.');
});

test('expired sign-in', async () => {
  assert.match((await run([reply(401, { detail: 'x' })])).error.message, /sign in again/);
});
