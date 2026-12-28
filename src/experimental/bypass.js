'use strict';

const { execFile } = require('node:child_process');
const path = require('node:path');
const { promisify } = require('node:util');
const { planMatch } = require('../bracket');
const { resolveTeam, SUPPORTED_DURATIONS, SUPPORTED_SUBSTITUTIONS } = require('../teams');

const execFileAsync = promisify(execFile);

const SUPPORTED_KITS = [0, 1];
let inFlight = false;

function buildBypassSpec(matches, request) {
  const base = planMatch(matches, request);
  if (base.status !== 200) {
    return { ok: false, status: base.status, code: base.code, executed: false };
  }

  const homeTeam = resolveTeam(base.plan.match.home.team);
  if (!homeTeam) {
    return { ok: false, status: 422, code: 'UNSUPPORTED_HOME_TEAM', team: base.plan.match.home.team, executed: false };
  }
  const awayTeam = resolveTeam(base.plan.match.away.team);
  if (!awayTeam) {
    return { ok: false, status: 422, code: 'UNSUPPORTED_AWAY_TEAM', team: base.plan.match.away.team, executed: false };
  }

  const { durationMinutes, substitutions } = base.plan.requestedRules;
  if (!Object.prototype.hasOwnProperty.call(SUPPORTED_DURATIONS, durationMinutes)) {
    return {
      ok: false, status: 422, code: 'UNSUPPORTED_DURATION',
      durationMinutes, supportedDurations: Object.keys(SUPPORTED_DURATIONS).map(Number), executed: false,
    };
  }
  if (!SUPPORTED_SUBSTITUTIONS.includes(substitutions)) {
    return {
      ok: false, status: 422, code: 'UNSUPPORTED_SUBSTITUTIONS',
      substitutions, supportedSubstitutions: SUPPORTED_SUBSTITUTIONS, executed: false,
    };
  }

  const homeKit = request.homeKit === undefined ? 0 : request.homeKit;
  const awayKit = request.awayKit === undefined ? 0 : request.awayKit;
  if (!SUPPORTED_KITS.includes(homeKit) || !SUPPORTED_KITS.includes(awayKit)) {
    return {
      ok: false, status: 422, code: 'UNSUPPORTED_KIT',
      homeKit, awayKit, supportedKits: SUPPORTED_KITS, executed: false,
    };
  }

  const slot = request.slot === undefined ? 8 : request.slot;
  if (!Number.isInteger(slot) || slot < 0 || slot > 9) {
    return { ok: false, status: 400, code: 'INVALID_SLOT', slot, executed: false };
  }

  return {
    ok: true,
    status: 200,
    spec: {
      key: base.plan.match.key,
      home: homeTeam,
      away: awayTeam,
      homeKit,
      awayKit,
      durationMinutes,
      durationCode: SUPPORTED_DURATIONS[durationMinutes],
      substitutions,
      slot,
      autoKickoff: false,
      target: 'pre_match_formation',
    },
  };
}

/**
 * Integração Node.js do Bypass A (SaveState + PINE IPC).
 * Impede duas preparações simultâneas em memória além do lock no adaptador Python.
 * Não deve ser ligada à rota POST /prepare até revisão do Head técnico.
 */
async function executeBypassPrepare(matches, request, options = {}) {
  if (inFlight) {
    return { ok: false, status: 409, code: 'CONCURRENT_PREPARE', executed: false };
  }

  const validated = buildBypassSpec(matches, request);
  if (!validated.ok) return validated;

  const {
    pythonBin = 'py',
    pythonArgs = ['-3'],
    host = '127.0.0.1',
    port = 28011,
    sstatesDir = process.env.PCSX2_SSTATES_DIR || 'D:\\Programas\\PCSX2\\sstates',
    timeoutMs = 30000,
    runner = execFileAsync,
  } = options;

  const scriptPath = path.resolve(__dirname, '../../scripts/prepare_match_bypass.py');
  const args = [
    ...pythonArgs,
    scriptPath,
    '--spec-json', JSON.stringify(validated.spec),
    '--slot', String(validated.spec.slot),
    '--sstates-dir', sstatesDir,
    '--host', host,
    '--port', String(port),
  ];

  if (options.panel) args.push('--panel');
  inFlight = true;
  try {
    const { stdout } = await runner(pythonBin, args, { timeout: timeoutMs });
    const result = JSON.parse(stdout.trim());
    return {
      ok: Boolean(result.ok),
      status: result.ok ? 200 : 500,
      code: result.ok ? 'PREPARED_BYPASS' : (result.code || 'BYPASS_ERROR'),
      executed: Boolean(result.ok),
      spec: validated.spec,
      result,
    };
  } catch (err) {
    let parsed = null;
    if (err && typeof err.stdout === 'string' && err.stdout.trim()) {
      try { parsed = JSON.parse(err.stdout.trim()); } catch { /* ignore */ }
    }
    return {
      ok: false,
      status: 500,
      code: parsed?.code || 'BYPASS_EXEC_FAILED',
      error: parsed?.error || err.message,
      executed: false,
      spec: validated.spec,
    };
  } finally {
    inFlight = false;
  }
}

module.exports = { buildBypassSpec, executeBypassPrepare, SUPPORTED_KITS };
