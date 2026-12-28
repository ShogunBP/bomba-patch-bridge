# Relatório Técnico — R08: Validação em Partida Ativa, `screen_id = 0`, Uniformes e Parsec

## 1. Ambiente e Escopo

- **Sistema operacional:** Windows 11 Pro (`10.0.26300`), PowerShell `5.1`
- **Repositório:** `ShogunBP/bomba-patch-bridge` — branch `feat/bridge-poc-panel` (base `6c5f158`)
- **Aplicação do placar (somente leitura):** `obs-tournament-bracket` na porta `3000` (nenhum resultado ou código alterado)
- **Painel da PoC:** `npm run poc -- --live` em `http://127.0.0.1:3100`
- **Emulador:** PCSX2 `v2.8.2` (`EnablePINE = true`, `PINESlot = 28011`)
- **ROM:** Bomba Patch 2009 8.4 (`SLPM-66374`, CRC `5B8DB9A9`) — ISO preservada
- **Templates locais (não versionados):** `Slot 7` (`screen_id = 30`, `Selecionar Uniforme`) e `Slot 8` (`screen_id = 16`, `Menu de Configuração`, `Figueirense x Botafogo`)
- **Screenshots:** armazenados fora do GitHub para preservar privacidade

## 2. Teste Durante Partida Real em Campo

- **Partida executada:** `Barcelona (169) × Real Madrid (179)` (`5 min`, `3 substituições`), iniciada até os jogadores em campo (`1st 00:00`).
- **Estado lido via PINE durante a partida:**
  ```json
  {
    "vm_status": 0,
    "screen_id": 31,
    "in_match": true,
    "home_id": 169,
    "away_id": 179,
    "committed_dur": 0,
    "committed_subs": 3
  }
  ```
- **Comportamento no painel (`Atualizar`):**
  - `status`: `PCSX2 indisponível`
  - `msg`: `Partida ativa ou estado desconhecido.`
  - `Preparar no PCSX2`: **desabilitado** (`disabled = true`)
- **Comportamento direto no backend (`POST /poc/prepare`):**
  - Recusado com `ACTIVE_MATCH_BLOCKED · Abortado: partida ativa em andamento; template não será carregado` (HTTP `500` — partida em campo preservada sem carregamento do `Slot 8`).
- **Verificação pós-tentativa:** a partida seguiu intacta (`in_match: true`, `home_id: 169`, `away_id: 179`, `committed_subs: 3`).
- **Classificação:** **Viável**.

## 3. Investigação da Ambiguidade de `screen_id = 0`

Leituras em boot frio de `0x003C7CF4` (`screen_id`) e do registrador vizinho `0x003C7CE8` (`menu_ctx`):

| Estado real observado | `0x003C7CF4` (`screen_id`) | `0x003C7CE8` (`menu_ctx`) | `in_match` | `committed_subs` |
| --- | --- | --- | --- | --- |
| Boot / Intro / Título | `255` (`0xFF`) | `1` | `false` | `0` |
| Menu Principal (`MATCH / M. LEAGUE / ...`) | **`0` (`0x00`)** | **`1`** | `false` | `0` |
| Seleção de Modo (`Amistoso / ...`) | `2` (`0x02`) | `2` | `false` | `0` |
| Menu de Configuração (`Slot 8`) | `16` (`0x10`) | — | `false` | `0` |
| Escalação Pré-Partida | `31` (`0x1F`) | — | `false` | `>= 3` |
| Partida em campo | `31` (`0x1F`) | — | `true` | `>= 3` |

- **Conclusão:** durante boot/intro/título, `screen_id` permaneceu em `255` (não `0`). Mesmo assim, adicionamos `ADDR_MENU_CTX = 0x003C7CE8` à leitura de `query()` e passamos a exigir `menu_ctx == 1` quando `screen_id == 0` em `--status` e `panel=True`, bloqueando qualquer estado ambíguo/transição.
- **Testes adicionados:** `test_panel_rejects_ambiguous_screen_zero_wrong_ctx` e `test_panel_rejects_boot_intro_screen` em `scripts/test_prepare_match_bypass.py`.
- **Classificação:** **Viável**.

## 4. Investigação e Implementação de Uniformes Independentes

### 4.1 Descoberta da causa raiz da limitação da R06

Diff diferencial na RAM EE (`0x003C8000..0x003CC000`) saindo de `Slot 7` (`Selecionar Uniforme`, `screen_id = 30`) para `Menu de Configuração` (`screen_id = 16`), alterando um lado por vez (`base (0,1)`, `home1 (1,1)`, `away0 (0,0)`):

| Endereço EE | Tipo | Papel | `base (0,1)` | `home1 (1,1)` | `away0 (0,0)` |
| --- | --- | --- | --- | --- | --- |
| **`0x003C9CE4`** | `uint8` | **`home_kit_mask`** (usado pelo handler `16 → 31`) | `0` (`0x00`) | **`63` (`0x3F`)** | `0` (`0x00`) |
| **`0x003C9CE5`** | `uint8` | **`away_kit_mask`** (usado pelo handler `16 → 31`) | **`63` (`0x3F`)** | **`63` (`0x3F`)** | `0` (`0x00`) |
| `0x003CA11C` | `uint8` | `home_kit` (seletor UI) | `0` | `1` | `0` |
| `0x003CA11D` | `uint8` | `away_kit` (seletor UI) | `1` | `1` | `0` |

Na transição `16 → 31`, o jogo normaliza `0x3F` (`0b00111111`) para `0x07` (`0b00000111`, camisa/calção/meião).

### 4.2 Validação visual em campo (`Barcelona [169] × Real Madrid [179]`)

| Configuração escrita em `Slot 8` | `0x3C9CE4/5` pós-`16 → 31` | Uniforme em campo (`Barcelona`) | Uniforme em campo (`Real Madrid`) |
| --- | --- | --- | --- |
| `(0, 0)` → `(0x00, 0x00)` | `(0, 0)` | **Blaugrana** (1º Titular) | **Branco** (1º Titular) |
| `(1, 1)` → `(0x3F, 0x3F)` | `(7, 7)` | **Amarelo** (2º Reserva) | **Azul-escuro** (2º Reserva) |
| `(1, 0)` → `(0x3F, 0x00)` | `(7, 0)` | **Amarelo** (2º Reserva) | **Branco** (1º Titular) |

### 4.3 Implementação aplicada

- [`scripts/prepare_match_bypass.py`](../../scripts/prepare_match_bypass.py): grava e relê `ADDR_HOME_KIT_MASK` (`0x003C9CE4`) e `ADDR_AWAY_KIT_MASK` (`0x003C9CE5`) junto com `0x003CA11C`/`0x003CA11D`; remove o override antigo que prendia o painel aos uniformes do `Slot 8`.
- [`src/poc.js`](../../src/poc.js): encaminha `homeKit`/`awayKit` (`0 | 1`) em `/poc/prepare` e valida os valores retornados.
- [`public/poc.html`](../../public/poc.html): adiciona seletores independentes **Uniforme P1 (Casa)** e **Uniforme P2 (Fora)** (`Titular` / `Reserva`), persistidos por confronto no navegador, exibidos no `confirm(...)` e na confirmação final.
- [`scripts/test_prepare_match_bypass.py`](../../scripts/test_prepare_match_bypass.py): adiciona `test_panel_applies_independent_kits` e `test_fails_on_kit_mask_readback_mismatch`.
- **Classificação:** **Viável**.

## 5. Teste com Dois Clientes Parsec

- **Status:** **Pendente** (não havia processo `parsecd` ativo nem dois clientes/controles remotos conectados nesta sessão).
- **Dispositivos observados no host:** apenas `XBOX Synthetic Gamepad Bus` listado pelo Windows (`HIDClass`), sem dois controles remotos Parsec simultâneos.
- Nenhum comportamento foi presumido sobre ordem de conexão ou reconexão de clientes remotos.

## 6. Testes Automatizados

| Suíte | Comando | Resultado |
| --- | --- | --- |
| Node.js (Bridge + PoC + Bypass) | `npm test` | **11/11 OK** |
| Python (Bypass A + `menu_ctx` + `kit_mask`) | `py -3 scripts/test_prepare_match_bypass.py` | **17/17 OK** |
| Python (navegação experimental por menus) | `py -3 scripts/test_prepare_match.py` | **6/6 OK** |

## 7. Limitações e Próximos Passos

- **Parsec multiplayer:** pendente de sessão real com dois clientes remotos conectados simultaneamente.
- **Confrontos com cores semelhantes:** os uniformes independentes foram comprovados em `Barcelona × Real Madrid`; vale conferir visualmente um confronto de cores semelhantes (ex.: `São Paulo × Internacional` ou `Milan × Flamengo`) usando o novo seletor `Titular`/`Reserva` do painel.
- **`POST /prepare`:** permanece desabilitado (`501`) fora do servidor de PoC (`/poc/prepare`).
- **Status HTTP de `ACTIVE_MATCH_BLOCKED`:** atualmente o bloqueio retorna HTTP `500` em vez de `409`; o bloqueio em si está funcionando corretamente e pode ser refinado em uma próxima limpeza.
