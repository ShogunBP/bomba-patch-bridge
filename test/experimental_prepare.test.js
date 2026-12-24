'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { listMatches } = require('../src/bracket');
const { resolveTeam } = require('../src/teams');
const { buildValidatedPrepSpec } = require('../src/experimental/prepare');

const state = {
  matches: [
    {
      id: 1,
      left: { team: 'Bayern de Munique', player: 'Brunao' },
      right: { team: 'Atlético Mineiro', player: 'dedizitoo' },
    },
    {
      id: 2,
      left: { team: 'Time Desconhecido FC', player: 'P1' },
      right: { team: 'Flamengo', player: 'P2' },
    },
  ],
  phase2: { oitavas: [], quartas: [], semis: [] },
  phase3: { left: { team: '', player: '' }, right: { team: '', player: '' } },
};

test('resolves all 32 tournament team aliases to verified SLPM-66374 IDs', () => {
  const pairs = [
    ['Bayern de Munique', 114],
    ['Botafogo', 85],
    ['Palmeiras', 95],
    ['Internacional', 94],
    ['Boca Juniors', 191],
    ['Barcelona', 169],
    ['Atlético de Madrid', 161],
    ['Real Madrid', 179],
    ['Sport Recife', 88],
    ['Corinthians', 195],
    ['São Paulo', 101],
    ['Manchester United', 81],
    ['Grêmio', 93],
    ['Atlético Mineiro', 86],
    ['Chelsea', 71],
    ['Náutico', 99],
    ['Cruzeiro', 87],
    ['Fluminense', 102],
    ['Juventus', 136],
    ['Brasiliense', 190],
    ['Inter de milão', 123],
    ['Milan', 133],
    ['Liverpool', 83],
    ['Paysandu', 193],
    ['Roma', 141],
    ['River Plate', 182],
    ['Santos', 98],
    ['Arsenal', 64],
    ['Atlético PR', 91],
    ['Paraná', 180],
    ['Vasco', 103],
    ['Flamengo', 89],
  ];
  for (const [name, expectedId] of pairs) {
    const t = resolveTeam(name);
    assert.ok(t, `Missing mapping for ${name}`);
    assert.equal(t.id, expectedId, `Wrong ID for ${name}`);
  }
});

test('validates supported fixture and rejects unsupported teams or rules explicitly', () => {
  const matches = listMatches(state);

  const ok = buildValidatedPrepSpec(matches, { key: '1:1', durationMinutes: 15, substitutions: 5 });
  assert.equal(ok.ok, true);
  assert.equal(ok.spec.home.id, 114);
  assert.equal(ok.spec.away.id, 86);
  assert.equal(ok.spec.durationCode, 2);
  assert.equal(ok.spec.autoKickoff, false);

  const badDur = buildValidatedPrepSpec(matches, { key: '1:1', durationMinutes: 12, substitutions: 3 });
  assert.equal(badDur.ok, false);
  assert.equal(badDur.status, 422);
  assert.equal(badDur.code, 'UNSUPPORTED_DURATION');

  const badSub = buildValidatedPrepSpec(matches, { key: '1:1', durationMinutes: 10, substitutions: 2 });
  assert.equal(badSub.ok, false);
  assert.equal(badSub.status, 422);
  assert.equal(badSub.code, 'UNSUPPORTED_SUBSTITUTIONS');

  const badTeam = buildValidatedPrepSpec(matches, { key: '1:2', durationMinutes: 10, substitutions: 3 });
  assert.equal(badTeam.ok, false);
  assert.equal(badTeam.status, 422);
  assert.equal(badTeam.code, 'UNSUPPORTED_HOME_TEAM');
});
