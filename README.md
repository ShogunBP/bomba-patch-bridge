# Bomba Patch Bridge

Experimental local service connecting [OBS Tournament Bracket](https://github.com/ShogunBP/obs-tournament-bracket) to PCSX2. The initial milestone is to configure a selected fixture and stop on the pre-match formation screen, leaving lineup decisions and kickoff to the players.

## Current status

- Implemented: read the bracket's `GET /api/state`, normalize fixtures across all three phases, and generate a non-executing preparation plan.
- Pending real Windows tests: game team mapping, match duration and substitution limit, menu navigation, controller assignment and verification of the final pre-match screen.
- No game commands or memory writes, no changes to the bracket, and no automatic kickoff. The emulator execution endpoint deliberately returns HTTP 501.

## Run locally

Requires Node.js 20+. Start the bracket server first (default port 3000), then:

```sh
npm test
npm start
```

Optional environment variables: `BRACKET_URL` (default http://127.0.0.1:3000), `BRIDGE_PORT` (default 3100). The Bridge binds to loopback only.

| Endpoint | Purpose |
|---|---|
| GET /health | Service status (not an emulator connectivity test) |
| GET /matches | Fetch and normalize current bracket fixtures |
| POST /prepare/plan | Validate fixture and return a dry-run plan |
| POST /prepare | Disabled until emulator navigation is verified |

Example request to `POST /prepare/plan`:

```json
{"key":"1:1","durationMinutes":10,"substitutions":3}
```

Fixture keys: `1:<id>`, `2:<round>:<id>` (oitavas, quartas, semis), `3:1` (final). Bracket left/top is the intended home side, right/bottom the away side; this does not prove controller assignment. Rule numbers are requested values, not confirmed game menu choices. Never infer P1/P2 from connection order.

## Investigation

See [Windows investigation protocol](docs/windows-investigation.md).

Later milestones: stable game-state detection, verified live and final scores, controlled writeback to the bracket, controller PIN identification, selected-player overlay and replay behavior. No ROM, BIOS, personal data, raw memory dumps or binary game files should be committed.
