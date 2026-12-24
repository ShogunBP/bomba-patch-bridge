'use strict';

/**
 * Mapeamento validado para Bomba Patch 2009 8.4 (SLPM-66374, CRC 5B8DB9A9).
 * Cada entrada vincula o nome normalizado aos metadados da tabela em RAM EE (0x003C00C0 + id * 16)
 * e à posição exata na grade da tela "Selecionar Time" (seção Clube).
 */
const TEAMS = [
  // Liga 0 (Clube row=0, col=0 — Premier League, IDs 64..83)
  { id: 64, gameName: 'Arsenal', leagueRow: 0, leagueCol: 0, index: 0, aliases: ['arsenal'] },
  { id: 71, gameName: 'Chelsea', leagueRow: 0, leagueCol: 0, index: 7, aliases: ['chelsea'] },
  { id: 81, gameName: 'Manchester United', leagueRow: 0, leagueCol: 0, index: 17, aliases: ['manchester united', 'man united'] },
  { id: 83, gameName: 'Liverpool', leagueRow: 0, leagueCol: 0, index: 19, aliases: ['liverpool'] },

  // Liga 1 (Clube row=0, col=1 — Brasileirão 2008, IDs 84..103)
  { id: 84, gameName: 'Figueirense', leagueRow: 0, leagueCol: 1, index: 0, aliases: ['figueirense'] },
  { id: 85, gameName: 'Botafogo', leagueRow: 0, leagueCol: 1, index: 1, aliases: ['botafogo'] },
  { id: 86, gameName: 'Atletico MG', leagueRow: 0, leagueCol: 1, index: 2, aliases: ['atletico mg', 'atletico mineiro', 'atletico-mg'] },
  { id: 87, gameName: 'Cruzeiro', leagueRow: 0, leagueCol: 1, index: 3, aliases: ['cruzeiro'] },
  { id: 88, gameName: 'Sport Recife', leagueRow: 0, leagueCol: 1, index: 4, aliases: ['sport recife', 'sport'] },
  { id: 89, gameName: 'Flamengo', leagueRow: 0, leagueCol: 1, index: 5, aliases: ['flamengo'] },
  { id: 91, gameName: 'Atletico PR', leagueRow: 0, leagueCol: 1, index: 7, aliases: ['atletico pr', 'atletico paranaense', 'athletico pr'] },
  { id: 93, gameName: 'Gremio', leagueRow: 0, leagueCol: 1, index: 9, aliases: ['gremio'] },
  { id: 94, gameName: 'Internacional', leagueRow: 0, leagueCol: 1, index: 10, aliases: ['internacional', 'inter'] },
  { id: 95, gameName: 'Palmeiras', leagueRow: 0, leagueCol: 1, index: 11, aliases: ['palmeiras'] },
  { id: 98, gameName: 'Santos', leagueRow: 0, leagueCol: 1, index: 14, aliases: ['santos'] },
  { id: 99, gameName: 'Nautico', leagueRow: 0, leagueCol: 1, index: 15, aliases: ['nautico'] },
  { id: 101, gameName: 'São Paulo', leagueRow: 0, leagueCol: 1, index: 17, aliases: ['sao paulo'] },
  { id: 102, gameName: 'Fluminense', leagueRow: 0, leagueCol: 1, index: 18, aliases: ['fluminense'] },
  { id: 103, gameName: 'Vasco', leagueRow: 0, leagueCol: 1, index: 19, aliases: ['vasco', 'vasco da gama'] },

  // Liga 2 (Clube row=0, col=2 — Bundesliga, IDs 104..121)
  { id: 114, gameName: 'Bayern Munich', leagueRow: 0, leagueCol: 2, index: 10, aliases: ['bayern munich', 'bayern de munique', 'bayern'] },

  // Liga 3 (Clube row=0, col=3 — Serie A, IDs 122..141)
  { id: 123, gameName: 'Inter Milan', leagueRow: 0, leagueCol: 3, index: 1, aliases: ['inter milan', 'inter de milao', 'internazionale'] },
  { id: 133, gameName: 'A C Milan', leagueRow: 0, leagueCol: 3, index: 11, aliases: ['a c milan', 'ac milan', 'milan'] },
  { id: 136, gameName: 'Juventus', leagueRow: 0, leagueCol: 3, index: 14, aliases: ['juventus'] },
  { id: 141, gameName: 'AS Roma', leagueRow: 0, leagueCol: 3, index: 19, aliases: ['as roma', 'roma'] },

  // Liga 5 (Clube row=1, col=1 — LFP / Espanha, IDs 160..179)
  { id: 161, gameName: 'Atletico Madrid', leagueRow: 1, leagueCol: 1, index: 1, aliases: ['atletico madrid', 'atletico de madrid'] },
  { id: 169, gameName: 'FC Barcelona', leagueRow: 1, leagueCol: 1, index: 9, aliases: ['fc barcelona', 'barcelona'] },
  { id: 179, gameName: 'Real Madrid', leagueRow: 1, leagueCol: 1, index: 19, aliases: ['real madrid'] },

  // Liga 6 (Clube row=1, col=2 — Outros Clubes A, IDs 180..199)
  { id: 180, gameName: 'Parana Clube', leagueRow: 1, leagueCol: 2, index: 0, aliases: ['parana clube', 'parana'] },
  { id: 182, gameName: 'River Plate', leagueRow: 1, leagueCol: 2, index: 2, aliases: ['river plate'] },
  { id: 190, gameName: 'Brasiliense', leagueRow: 1, leagueCol: 2, index: 10, aliases: ['brasiliense'] },
  { id: 191, gameName: 'Boca Juniors', leagueRow: 1, leagueCol: 2, index: 11, aliases: ['boca juniors'] },
  { id: 193, gameName: 'Paysandu', leagueRow: 1, leagueCol: 2, index: 13, aliases: ['paysandu'] },
  { id: 195, gameName: 'Corinthians', leagueRow: 1, leagueCol: 2, index: 15, aliases: ['corinthians'] },
];

const SUPPORTED_DURATIONS = {
  5: 0,
  10: 1,
  15: 2,
  20: 3,
  25: 4,
  30: 5,
};

const SUPPORTED_SUBSTITUTIONS = [3, 4, 5, 6];

function normalizeName(name) {
  return String(name || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
}

function resolveTeam(teamName) {
  const key = normalizeName(teamName);
  if (!key) return null;
  return TEAMS.find(t => t.aliases.includes(key) || normalizeName(t.gameName) === key) || null;
}

module.exports = {
  TEAMS,
  SUPPORTED_DURATIONS,
  SUPPORTED_SUBSTITUTIONS,
  normalizeName,
  resolveTeam,
};
