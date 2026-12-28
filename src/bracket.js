'use strict';
const ROUNDS = ['oitavas', 'quartas', 'semis'];

function listMatches(state) {
  if (!Array.isArray(state?.matches) || !state.phase2 || !state.phase3)
    throw new Error('Unexpected tournament state');
  function entry(match, phase, round, id) {
    const a = phase === 2 ? match.top : match.left;
    const b = phase === 2 ? match.bottom : match.right;
    const side = value => ({ ...(value?.logo ? { logo: value.logo } : {}), team: String(value?.team ?? '').trim(), player: String(value?.player ?? '').trim() });
    const home = side(a), away = side(b);
    return {
      key: phase === 2 ? `2:${round}:${id}` : `${phase}:${id}`,
      phase, round, id, home, away, started: Boolean(match.started),
      ended: Boolean(match.ended || match.qualified || match.winner),
      complete: Boolean(home.team && away.team && home.player && away.player)
    };
  }
  const result = state.matches.map(m => entry(m, 1, null, m.id));
  for (const round of ROUNDS) {
    if (!Array.isArray(state.phase2[round])) throw new Error('Missing round: ' + round);
    result.push(...state.phase2[round].map(m => entry(m, 2, round, m.id)));
  }
  result.push(entry(state.phase3, 3, null, 1));
  return result;
}

async function getMatches(baseUrl, fetcher = fetch) {
  const response = await fetcher(new URL('/api/state', baseUrl), {
    signal: AbortSignal.timeout(5000), redirect: 'error'
  });
  if (!response.ok) throw new Error('Bracket HTTP ' + response.status);
  return listMatches(await response.json());
}

function planMatch(matches, request) {
  if (typeof request?.key !== 'string' ||
      !Number.isInteger(request.durationMinutes) || request.durationMinutes <= 0 ||
      !Number.isInteger(request.substitutions) || request.substitutions < 0) {
    return { status: 400, code: 'INVALID_REQUEST' };
  }
  const match = matches.find(m => m.key === request.key);
  if (!match) return { status: 404, code: 'MATCH_NOT_FOUND' };
  if (!match.complete || match.started || match.ended || matches.some(m => m.started && !m.ended))
    return { status: 409, code: 'MATCH_NOT_PREPARABLE' };
  return {
    status: 200, code: 'PLAN_ONLY',
    plan: {
      match, requestedRules: { durationMinutes: request.durationMinutes, substitutions: request.substitutions },
      target: 'pre_match_formation', autoKickoff: false,
      validation: {
        teamMapping: 'unverified', gameRuleValues: 'unverified',
        controllerAssignment: 'unverified', emulatorNavigation: 'unverified'
      }
    }
  };
}
module.exports = { listMatches, getMatches, planMatch };
