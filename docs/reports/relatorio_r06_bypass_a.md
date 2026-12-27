# Relatório técnico — R06: Implementação e estabilização do Bypass A

**Repositório:** `ShogunBP/bomba-patch-bridge`  
**Branch:** `feat/match-preparation-investigation` (base `e241e07`)  
**Arquitetura principal:** **Bypass A (`SaveState + PINE IPC`)**  
**Alternativa experimental preservada:** navegação tradicional por menus (`scripts/prepare_match.py` + `src/experimental/prepare.js`)  
**Endpoint de produção:** `POST /prepare` permanece desabilitado (HTTP `501`).  

---

## 1. Implementação entregue

| Arquivo | Função |
| --- | --- |
| `scripts/prepare_match_bypass.py` | Adaptador Python do Bypass A com `--slot` configurável, validação de emulador/ROM/template, bloqueio em partida ativa, exclusão mútua por lockfile, releitura obrigatória pós-escrita, confirmação de foco e `SendInput` para `1× Círculo`, validação pós-transição e saída JSON estruturada. |
| `src/experimental/bypass.js` | Integração Node.js reutilizando `src/bracket.js` e `src/teams.js`. Aceita `durationMinutes`, `substitutions`, `homeKit`, `awayKit` e `slot`. Aplica lock em memória (`409 CONCURRENT_PREPARE`) além do lock do adaptador Python. |
| `scripts/test_prepare_match_bypass.py` | **8 testes automatizados** cobrindo fluxo feliz, partida ativa, lock concorrente, template ausente, template incompatível, ROM incompatível, divergência na releitura e desconexão do PINE. |
| `test/experimental_bypass.test.js` | **3 testes Node.js** cobrindo spec com uniformes/slot, rejeição de kit/slot inválidos e bloqueio concorrente. |

---

## 2. Mapa consolidado de endereços EE (`SLPM-66374` / CRC `5B8DB9A9`)

| Endereço EE | Tipo | Descrição | Status na R06 |
| --- | --- | --- | --- |
| `0x003C7CF4` | `uint32` | `screen_id` (`16` = Regras, `30` = Uniforme, `31` = Menu/Escalação/Partida) | Confirmado |
| `0x003CA3F8` | `uint32` | `stats_ptr` (`0` fora de partida, `!= 0` em partida ativa) | Confirmado |
| `0x003CA11C` | `uint8` | `home_kit` (`0` = 1º uniforme, `1` = 2º uniforme) na tela `Selecionar Uniforme` (`30`) | **Mapeado na R06** *(ver ressalva na seção 4)* |
| `0x003CA11D` | `uint8` | `away_kit` (`0` = 1º uniforme, `1` = 2º uniforme) na tela `Selecionar Uniforme` (`30`) | **Mapeado na R06** *(ver ressalva na seção 4)* |
| `0x005715B0` | `uint16` | `Home Team ID` | Confirmado |
| `0x005715B2` | `uint16` | `Away Team ID` | Confirmado |
| **`0x005715C0`** | `uint8` | **`committed_duration_code`** (`0=5m, 1=10m, 2=15m, 3=20m, 4=25m, 5=30m`) pós-transição `16 → 31` | **Confirmado na R06 em campo real!** |
| **`0x005715C3`** | `uint8` | **`committed_subs`** (`3..6`) pós-transição `16 → 31` | Confirmado |
| `0x008AE060` | `uint8` | `rules_row` (deve ser `0` no template `Slot 8`) | Confirmado |
| `0x008AEC06` | `uint8` | `cfg_subs` no `Menu de Configuração` (`16`) | Confirmado |
| `0x008AEF56` | `uint8` | `cfg_dur` no `Menu de Configuração` (`16`) | Confirmado |

---

## 3. Validação real das regras em campo (duração efetiva e uniformes)

### 3.1 Duração efetiva cronometrada em partida real

| Duração configurada via Bypass A | `0x005715C0` pós-transição | Cronômetro medido em `5 s` reais | Taxa teórica esperada (`90/D × 5s`) | Resultado |
| --- | --- | --- | --- | --- |
| **`5 min.`** (`code = 0`) | `0` | `00:03 → 01:33` (**`90 s`** de jogo) | `90,0 s` | **Confirmado** (1º tempo encerrou no `Intervalo` em ~2m30s reais) |
| **`20 min.`** (`code = 3`) | `3` | `00:00 → 00:23` (**`23 s`** de jogo) | `22,5 s` | **Confirmado** |

### 3.2 Uniformes (`0x003CA11C` / `0x003CA11D`) — observação importante

- Na tela `Selecionar Uniforme` (`screen_id = 30`, `Slot 7`), o par contíguo **`0x003CA11C` (`home_kit`) / `0x003CA11D` (`away_kit`)** é o único par adjacente em toda a RAM de 32 MB que alterna entre `0` (`1º Uniforme`) e `1` (`2º Uniforme`).
- **Ressalva comprovada em teste de campo:** No `Slot 8` (`Menu de Configuração`, salvo de `Figueirense x Botafogo`), `0x003CA11C = 0` e `0x003CA11D = 1`. Alterar apenas `0x003CA11D` para `0` dentro do `Slot 8` **não** fez o `Real Madrid` vestir o uniforme branco em campo — o jogo manteve o kit reserva azul-escuro pré-selecionado no estado interno do `Slot 8`. Portanto, para controle efetivo e independente de uniforme titular/reserva em produção, o próximo passo é mapear o byte definitivo de kit gravado pelo handler da tela `30` (ou manter templates separados para `(0,0)` e `(0,1)`).

---

## 4. Geração do template (`Slot 8`) — manual e nunca versionado

Save states (`*.p2s`) estão no `.gitignore` e **não** são versionados no GitHub. Para gerar um template limpo no `PCSX2 v2.8.2` (`SLPM-66374`, CRC `5B8DB9A9`):

1. Abra o PCSX2 com `EnablePINE = true`, `PINESlot = 28011` e bindings duplos (`SDL` + `Keyboard`) em `[Pad1]` e `[Pad2]`.
2. Acesse `MATCH → Amistoso → Configuração do Jogador`.
3. Coloque **`Pad1` em `CASA`** e **`Pad2` em `FORA`**, e confirme `OK`.
4. Selecione dois clubes quaisquer sem choque de cores (recomendado para evitar que o jogo selecione automaticamente o 2º uniforme do visitante).
5. Confirme `Selecionar Uniforme` para entrar em `Menu de Configuração` (`screen_id = 16`, cursor em `"Para opções de formação"`, `rules_row = 0`).
6. Salve o estado no **Slot 8** (ou outro slot configurado via `--slot`). **Nunca** sobrescreva o `Slot 1` ou saves do usuário.

---

## 5. Resultados dos testes reais (16 confrontos / 32 times + cenários de falha)

Executados no `PCSX2 v2.8.2` diretamente via `executeBypassPrepare` (`src/experimental/bypass.js`):

| Chave | Confronto (`Casa x Fora`) | IDs (`C`/`F`) | Duração (`code`) | Subs | Tempo (`ms`) | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `1:1` | `Bayern de Munique x Arsenal` | `114 / 64` | `5 min.` (`0`) | `3` | `1943` | **OK** |
| `1:2` | `Botafogo x Náutico` | `85 / 99` | `10 min.` (`1`) | `4` | `1301` | **OK** |
| `1:3` | `Palmeiras x Boca Juniors` | `95 / 191` | `15 min.` (`2`) | `5` | `1277` | **OK** |
| `1:4` | `Internacional x Liverpool` | `94 / 83` | `20 min.` (`3`) | `6` | `1475` | **OK** |
| `1:5` | `Barcelona x Atlético de Madrid` | `169 / 161` | `25 min.` (`4`) | `3` | `2073` | **OK** |
| `1:6` | `Real Madrid x Atlético PR` | `179 / 91` | `30 min.` (`5`) | `4` | `1448` | **OK** |
| `1:7` | `Sport Recife x Paraná` | `88 / 180` | `5 min.` (`0`) | `5` | `1169` | **OK** |
| `1:8` | `Corinthians x Santos` | `195 / 98` | `10 min.` (`1`) | `6` | `1335` | **OK** |
| `1:9` | `São Paulo x River Plate` | `101 / 182` | `15 min.` (`2`) | `3` | `1330` | **OK** |
| `1:10` | `Manchester United x Brasiliense` | `81 / 190` | `20 min.` (`3`) | `4` | `1403` | **OK** |
| `1:11` | `Grêmio x Vasco` | `93 / 103` | `25 min.` (`4`) | `5` | `1412` | **OK** |
| `1:12` | `Atlético Mineiro x Inter de Milão` | `86 / 123` | `30 min.` (`5`) | `6` | `1308` | **OK** |
| `1:13` | `Chelsea x Roma` | `71 / 141` | `5 min.` (`0`) | `3` | `1174` | **OK** |
| `1:14` | `Cruzeiro x Paysandu` | `87 / 193` | `10 min.` (`1`) | `4` | `1203` | **OK** |
| `1:15` | `Fluminense x Milan` | `102 / 133` | `15 min.` (`2`) | `5` | `1346` | **OK** |
| `1:16` | `Juventus x Flamengo` | `136 / 89` | `20 min.` (`3`) | `6` | `1408` | **OK** |

- **Benchmark dos 16 confrontos consecutivos:** `16/16` aprovados — **mínimo `1.169 ms`**, **média `1.413 ms`**, **máximo `2.073 ms`**.
- **Inversão de mandante/visitante (`Arsenal [64] x Bayern [114]`):** `PREPARED_BYPASS` em `1.458 ms`.
- **Template ausente (`slot: 9`):** bloqueado com `TEMPLATE_INVALID`.
- **Desconexão PINE (porta `28099`):** bloqueado com `PINE_DISCONNECTED`.
- **Suítes automatizadas:** `8/8` (`test_prepare_match_bypass.py`) + `6/6` (`test_prepare_match.py`) + `9/9` (`npm test`) = **`23/23` aprovados**.

---

## 6. Contrato de integração Node.js (`src/experimental/bypass.js`)

```js
const { executeBypassPrepare } = require('./src/experimental/bypass');

const res = await executeBypassPrepare(matches, {
  key: '1:1',
  durationMinutes: 10, // 5 | 10 | 15 | 20 | 25 | 30
  substitutions: 3,    // 3 | 4 | 5 | 6
  homeKit: 0,          // 0 (titular) | 1 (reserva)
  awayKit: 0,          // 0 (titular) | 1 (reserva)
  slot: 8,             // 0..9 (padrão 8)
});
```

**Retorno de sucesso (`status: 200`, `code: "PREPARED_BYPASS"`):**

```json
{
  "ok": true,
  "status": 200,
  "code": "PREPARED_BYPASS",
  "executed": true,
  "result": {
    "ok": true,
    "method": "bypass_a_savestate_pine",
    "slot": 8,
    "screen_id": 31,
    "in_match": false,
    "auto_kickoff": false,
    "stopped_at": "pre_match_formation",
    "home_id": 114,
    "away_id": 64,
    "home_kit": 0,
    "away_kit": 0,
    "committed_duration_code": 0,
    "duration_minutes": 5,
    "committed_subs": 3,
    "elapsed_ms": 1943
  }
}
```
