'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { listMatches, planMatch } = require('../src/bracket');
const { createServer } = require('../src/server');
const left = { team: 'Team A', player: 'Player A' };
const right = { team: 'Team B', player: 'Player B' };
const state = {
  matches: [{ id: 1, left, right }],
  phase2: { oitavas: [{ id: 1, top: left, bottom: right }], quartas: [], semis: [] },
  phase3: { left: { team: '', player: '' }, right }
};
const request = { key: '1:1', durationMinutes: 10, substitutions: 3 };
test('maps phase-specific sides and unique keys', () => {
  const matches = listMatches(state);
  assert.deepEqual(matches.map(m => m.key), ['1:1', '2:oitavas:1', '3:1']);
  assert.deepEqual(matches[1].home, left);
  assert.equal(matches[2].complete, false);
});
test('plans without executing, with explicit requested rules', () => {
  const result = planMatch(listMatches(state), request);
  assert.equal(result.status, 200);
  assert.deepEqual(result.plan.requestedRules, { durationMinutes: 10, substitutions: 3 });
  assert.equal(result.plan.autoKickoff, false);
  assert.equal(result.plan.validation.gameRuleValues, 'unverified');
});
test('rejects missing, incomplete, ended, active and invalid fixtures', () => {
  const matches = listMatches(state);
  assert.equal(planMatch(matches, { ...request, key: '1:99' }).status, 404);
  assert.equal(planMatch(matches, { ...request, key: '3:1' }).status, 409);
  assert.equal(planMatch([{ ...matches[0], ended: true }], request).status, 409);
  assert.equal(planMatch([matches[0], { ...matches[1], started: true }], request).status, 409);
  assert.equal(planMatch(matches, { ...request, durationMinutes: 0 }).status, 400);
});
test('HTTP reads mocked bracket and refuses real preparation', async t => {
  const server = createServer({ fetcher: async url => {
    assert.equal(url.pathname, '/api/state');
    return { ok: true, json: async () => state };
  } });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = 'http://127.0.0.1:' + server.address().port;
  const list = await fetch(base + '/matches').then(r => r.json());
  assert.equal(list.matches.length, 3);
  const opts = { method: 'POST', body: JSON.stringify(request) };
  const response = await fetch(base + '/prepare/plan', opts);
  assert.equal(response.status, 200);
  assert.equal((await response.json()).executed, false);
  const blocked = await fetch(base + '/prepare', opts);
  assert.equal(blocked.status, 501);
  assert.equal((await blocked.json()).executed, false);
});
