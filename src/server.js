'use strict';
const http = require('node:http');
const { getMatches, planMatch } = require('./bracket');

function json(res, status, body) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(body));
}

async function readBody(req) {
  let length = 0;
  const chunks = [];
  for await (const chunk of req) {
    length += chunk.length;
    if (length > 8192) throw new Error('Request too large');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

function createServer({ bracketUrl = 'http://127.0.0.1:3000', fetcher = fetch } = {}) {
  return http.createServer(async (req, res) => {
    const path = req.url;
    if (req.method === 'GET' && path === '/health')
      return json(res, 200, { status: 'ok', emulator: 'not_connected', preparation: 'unverified' });
    if (req.method === 'POST' && path === '/prepare')
      return json(res, 501, { code: 'PREPARATION_UNVERIFIED', executed: false });
    if (req.method === 'GET' && path === '/matches') {
      try { return json(res, 200, { matches: await getMatches(bracketUrl, fetcher) }); }
      catch { return json(res, 502, { code: 'BRACKET_UNAVAILABLE' }); }
    }
    if (req.method === 'POST' && path === '/prepare/plan') {
      let body;
      try { body = await readBody(req); }
      catch { return json(res, 400, { code: 'INVALID_JSON' }); }
      try {
        const result = planMatch(await getMatches(bracketUrl, fetcher), body);
        const { status, ...payload } = result;
        return json(res, status, { ...payload, executed: false });
      } catch { return json(res, 502, { code: 'BRACKET_UNAVAILABLE' }); }
    }
    return json(res, 404, { code: 'NOT_FOUND' });
  });
}
if (require.main === module) {
  const port = Number(process.env.BRIDGE_PORT || 3100);
  createServer({ bracketUrl: process.env.BRACKET_URL || 'http://127.0.0.1:3000' })
    .listen(port, '127.0.0.1', () => console.log('Bridge listening on 127.0.0.1:' + port));
}
module.exports = { createServer };
