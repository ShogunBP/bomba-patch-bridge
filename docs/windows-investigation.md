# Windows investigation — priority: match preparation

## Context

Target PCSX2 v2.8.2, Bomba Patch 2009 8.4, game serial SLPM-66374, CRC 5B8DB9A9. Reconfirm the exact local build and ISO fingerprint. PINE loopback TCP 28011 has been reported working in the earlier investigation. Previously reported candidate read-only telemetry: score uint16 at EE 0x005CDA1C and 0x005CDA1E. Revalidate locally; do not use these offsets for configuration or infer match completion from them.

## Assignment to Windows agent

Clone or update this repository on the actual Windows host. Run tests and exercise the local Bridge against the real bracket (or a synthetic test bracket). Do not modify tournament results, ISO, emulator executable or player data. Preserve current emulator configuration and create backups before any approved change. Use only a disposable test match.

1. Confirm PCSX2 version, game identity, PINE connectivity and real Windows input capabilities. Record the starting game screen and supported controllers. No need to publish machine-specific paths.
2. Manually map the menu route from a reproducible initial state to the final pre-match formation screen. List every screen, selection, and success signal. Find a reliable way to return to the starting state without losing tournament data.
3. Investigate how to identify a team by its bracket name. Record its in-game category, display name and disambiguation; explore read-only memory candidates via controlled before/after reads. Never assume a team ID equals its bracket ID.
4. Identify the available duration options and substitution settings. Change one setting at a time, then reverse it and repeat to rule out coincidental memory changes. Distinguish a setting that is configurable from a setting that is fixed by match mode.
5. Test controlled menu navigation via a suitable isolated input adapter, checking the expected screen after each transition. Prefer this over unverified memory writes. Stop on unexpected screens, timeouts, wrong teams or any active match. Do not send the kickoff confirmation.
6. Make a proof-of-concept accepting a normalized preparation plan (fixture, teams, duration and substitution limit). Add a separate experimental adapter; keep the production execution endpoint disabled until the evidence is reviewed. Use team mappings and supported rule values validated specifically for this ROM build.
7. Repeat with at least three distinct test fixtures, including swapped sides, two duration values if available and two substitution limits if available. Repeat after restarting the emulator. Verify each team and rules on screen and confirm both players can change their lineups before manually starting.
8. Submit sanitized evidence as a report: actions, expected vs observed outcomes, repeatability, limitations, screenshots without personal data if appropriate, and code/tests. Report not-supported settings rather than silently substituting defaults.

## Acceptance gate

- Correct fixture teams and home/away orientation verified independently.
- Requested duration and substitution limit both verified, or unsupported requests explicitly rejected.
- Stops at formation / pre-match screen without starting gameplay.
- Failure does not advance the game or alter bracket scores.
- Works across distinct fixtures and a fresh emulator session.
- P1/P2 assignment is separately tested with two Parsec clients before competitive use.

## Future integration

Read bracket state with GET /api/state and optionally SSE GET /api/events. Eventual result updates use phase-specific PATCH endpoints only after final-state detection, participant identity and duplicate-event prevention are proven. The current bridge does not send those requests.
