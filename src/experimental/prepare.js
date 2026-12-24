'use strict';

const { execFile } = require('node:child_process');
const path = require('node:path');
const { promisify } = require('node:util');
const { planMatch } = require('../bracket');
const { resolveTeam, SUPPORTED_DURATIONS, SUPPORTED_SUBSTITUTIONS } = require('../teams');

const execFileAsync = promisify(execFile);

/**
 * Valida um plano de preparação contra os times e regras suportados na build SLPM-66374.
 * Rejeita explicitamente valores não suportados sem substituir por padrões silenciosamente.
 */
function buildValidatedPrepSpec(matches, request) {
  const base = planMatch(matches, request);
  if (base.status !== 200) {
    return { ok: false, status: base.status, code: base.code, executed: false };
  }

  const homeTeam = resolveTeam(base.plan.match.home.team);
  if (!homeTeam) {
    return {
      ok: false,
      status: 422,
      code: 'UNSUPPORTED_HOME_TEAM',
      team: base.plan.match.home.team,
      executed: false,
    };
  }

  const awayTeam = resolveTeam(base.plan.match.away.team);
  if (!awayTeam) {
    return {
      ok: false,
      status: 422,
      code: 'UNSUPPORTED_AWAY_TEAM',
      team: base.plan.match.away.team,
      executed: false,
    };
  }

  const { durationMinutes, substitutions } = base.plan.requestedRules;
  if (!Object.prototype.hasOwnProperty.call(SUPPORTED_DURATIONS, durationMinutes)) {
    return {
      ok: false,
      status: 422,
      code: 'UNSUPPORTED_DURATION',
      durationMinutes,
      supportedDurations: Object.keys(SUPPORTED_DURATIONS).map(Number),
      executed: false,
    };
  }

  if (!SUPPORTED_SUBSTITUTIONS.includes(substitutions)) {
    return {
      ok: false,
      status: 422,
      code: 'UNSUPPORTED_SUBSTITUTIONS',
      substitutions,
      supportedSubstitutions: SUPPORTED_SUBSTITUTIONS,
      executed: false,
    };
  }

  return {
    ok: true,
    status: 200,
    spec: {
      key: base.plan.match.key,
      home: homeTeam,
      away: awayTeam,
      durationMinutes,
      durationCode: SUPPORTED_DURATIONS[durationMinutes],
      substitutions,
      autoKickoff: false,
      target: 'pre_match_formation',
    },
  };
}

/**
 * Adaptador experimental que delega a navegação controlada ao script Python (PINE + SendInput).
 * Não deve ser exposto em produção na rota POST /prepare sem revisão do Head técnico.
 */
async function executeExperimentalPrepare(matches, request, { pythonBin = 'py', pythonArgs = ['-3'], timeoutMs = 60000 } = {}) {
  const validated = buildValidatedPrepSpec(matches, request);
  if (!validated.ok) return validated;

  const scriptPath = path.resolve(__dirname, '../../scripts/prepare_match.py');
  const args = [
    ...pythonArgs,
    scriptPath,
    '--spec-json',
    JSON.stringify(validated.spec),
  ];

  const { stdout, stderr } = await execFileAsync(pythonBin, args, { timeout: timeoutMs });
  return {
    ok: true,
    status: 200,
    code: 'PREPARED_PRE_MATCH',
    executed: true,
    spec: validated.spec,
    result: JSON.parse(stdout.trim()),
    stderr: stderr ? stderr.trim() : '',
  };
}

module.exports = { buildValidatedPrepSpec, executeExperimentalPrepare };
