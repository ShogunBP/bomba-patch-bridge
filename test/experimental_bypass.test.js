'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { listMatches } = require('../src/bracket');
const { buildBypassSpec, executeBypassPrepare } = require('../src/experimental/bypass');

const state = {
  matches: [
    { id: 1, left: { team: 'Boca Juniors', player: 'P1' }, right: { team: 'Real Madrid', player: 'P2' } },
  ],
  phase2: { oitavas: [], quartas: [], semis: [] },
  phase3: { left: { team: '', player: '' }, right: { team: '', player: '' } },
};

test('builds valid Bypass A spec with independent kits and configurable slot', () => {
  const matches = listMatches(state);
  const res = buildBypassSpec(matches, { key: '1:1', durationMinutes: 15, substitutions: 5, homeKit: 0, awayKit: 1, slot: 8 });
  assert.equal(res.ok, true);
  assert.equal(res.spec.home.id, 191);
  assert.equal(res.spec.away.id, 179);
  assert.equal(res.spec.homeKit, 0);
  assert.equal(res.spec.awayKit, 1);
  assert.equal(res.spec.slot, 8);
  assert.equal(res.spec.autoKickoff, false);
});

test('rejects invalid kit or slot values explicitly', () => {
  const matches = listMatches(state);
  assert.equal(buildBypassSpec(matches, { key: '1:1', durationMinutes: 10, substitutions: 3, homeKit: 2 }).code, 'UNSUPPORTED_KIT');
  assert.equal(buildBypassSpec(matches, { key: '1:1', durationMinutes: 10, substitutions: 3, slot: 12 }).code, 'INVALID_SLOT');
});

test('blocks concurrent Bypass A preparations via Node in-flight lock', async () => {
  const matches = listMatches(state);
  let release;
  const runner = () => new Promise(resolve => {
    release = () => resolve({ stdout: JSON.stringify({ ok: true, screen_id: 31 }) });
  });
  const first = executeBypassPrepare(matches, { key: '1:1', durationMinutes: 10, substitutions: 3 }, { runner });
  const second = await executeBypassPrepare(matches, { key: '1:1', durationMinutes: 10, substitutions: 3 }, { runner });
  assert.equal(second.ok, false);
  assert.equal(second.status, 409);
  assert.equal(second.code, 'CONCURRENT_PREPARE');
  release();
  const firstRes = await first;
  assert.equal(firstRes.ok, true);
});
