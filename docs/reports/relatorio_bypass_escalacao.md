# Relatório técnico — Bypass de preparação de partida (`SaveState + PINE IPC`)

**Projeto:** `bomba-patch-bridge` (PCSX2 v2.8.2 + Bomba Patch 2009 8.4 / `SLPM-66374` / CRC `5B8DB9A9`)  
**Branch:** `feat/match-preparation-investigation`  
**Status:** **Comprovado (viável)** — abre diretamente a tela de escalação em ~3,5 s sem navegação visível pelos menus e sem modificar a ISO.  
**Endpoint de produção:** `POST /prepare` permanece desabilitado (HTTP `501`). A automação por menus (`scripts/prepare_match.py`) é preservada como alternativa experimental.

---

## 1. Comparação das estratégias de bypass

| Abordagem | Resultado | Análise |
| --- | --- | --- |
| **Bypass A — Save state em `Menu de Configuração` (`screen_id = 16`, `Slot 8`) + escrita PINE (`Home`/`Away`/`Subs`/`Duration`) + `1× Círculo`** | **COMPROVADO (Recomendado)** | A transição nativa `16 → 31` do próprio jogo carrega do disco (sem tocar na ISO) os elencos reais, formações, escudos, torcida, bandeirinhas e uniformes dos dois times em ~3,5 s. Funciona tanto após reinício do PCSX2 quanto por *hot-swap* direto de outra tela de escalação. |
| **Bypass B — Save state em `Selecionar Uniforme` (`screen_id = 30`, `Slot 7`) + escrita PINE** | Não necessário como primário | Os mesmos endereços `0x005715B0`/`0x005715B2` já contêm os IDs na tela `30`, mas ainda exigiria avançar `30 → 16 → 31` e configurar regras manualmente. |
| **Escrita direta apenas em `screen_id = 31` (sem passar pela transição `16 → 31`)** | Inviável / frágil | Na transição `16 → 31`, o motor carrega do disco os elencos, gráficos, escudos, bandeirinhas e uniformes e copia `(Home, Away)` para `0x0038D9E8` e `0x005CCE2A`. Alterar apenas `0x005715B0`/`B2` já em `31` não dispara o loader nativo da partida. |

---

## 2. Comparação estrutural antes (`screen_id = 16`) e depois (`screen_id = 31`)

| Endereço EE | Tipo | Em `Menu de Configuração` (`16`) | Em `Escalação` (`31`) | Em `Partida Ativa` (`in_match`) | Papel no Bypass A |
| --- | --- | --- | --- | --- | --- |
| `0x003C7CF4` | `uint32` | `16` | `31` | `31` | Confirma transição `16 → 31` |
| `0x003CA3F8` | `uint32` | `0` | `0` | `0x00C80250` | Garante `in_match = false` na escalação |
| **`0x005715B0`** | `uint16` | `Home Team ID` (ex.: `84`) | `Home Team ID` | `Home Team ID` | **Escrito via `OP_WRITE16`** |
| **`0x005715B2`** | `uint16` | `Away Team ID` (ex.: `85`) | `Away Team ID` | `Away Team ID` | **Escrito via `OP_WRITE16`** |
| `0x006EDC74` | `uint32` | `0` (antes do load) | Cópia `(Home, Away)` | Cópia `(Home, Away)` | **Não precisa ser escrito** |
| **`0x008AEC06`** | `uint8` | `Subs` (`3..6`) | Overlay reaproveitado | — | **Escrito via `OP_WRITE8`** |
| **`0x008AEF56`** | `uint8` | `Duration` (`0=5m..5=30m`) | Overlay reaproveitado | — | **Escrito via `OP_WRITE8`** |
| `0x005715C3` | `uint8` | `0` | `committed_subs` (`3..6`) | `committed_subs` | Confirma limite de substituições pós-transição |

> **Nota sobre PINE IPC:** Os opcodes oficiais `MsgSaveState (9)` e `MsgLoadState (10)` do PCSX2 `v2.8.2` funcionaram nativamente sobre TCP `127.0.0.1:28011`, eliminando a necessidade de hotkeys `F1`/`F3` para carregar o template `Slot 8`.

---

## 3. Evidências de validação real no Windows (`PCSX2 v2.8.2`)

Template `Slot 8` gerado uma única vez em `Menu de Configuração` (`screen_id = 16`, `rules_row = 0`) com **P1 = CASA** e **P2 = FORA** (partida dummy `Figueirense [84] x Botafogo [85]`):

| Teste | Cenário de disparo | Times e regras aplicados via PINE | Resultado observado |
| --- | --- | --- | --- |
| **Bypass A — Teste 1** | Carregamento de `Slot 8` na mesma sessão | `Boca Juniors (191)` x `Real Madrid (179)`, `15 min. (code=2)`, `5` subs | **Abriu em ~3,5 s** com elencos reais (`Riquelme, Palermo, Casillas, Cannavaro, Robben, Raul, V. Nistelrooy`), escudos corretos, `committed_subs = 5`, ambos os menus `Time da casa` e `Time de fora` ativos. |
| **Edição de escalação + Kickoff** | Continuação do Teste 1 | `P1` → `Config. rápida`, `P2` → `Config. Auto`, depois ambos `Iniciar partida` | Ambos os jogadores editaram o menu de escalação e iniciaram a partida normalmente. Em campo: **uniformes reais dos dois times** (Boca 1º uniforme azul/amarelo, Real Madrid 2º uniforme azul escuro), bandeirinha/torcida do Boca, placar HUD `[Boca] 0 - 0 [Real]` (`1st 00:00`), cursores `1` (`Palacio`) e `2` (`V. Nistelrooy`) ativos e `poc_placar_pine.py` lendo `0 x 0` (`stats_ptr = 0x00C80250`). |
| **Bypass A — Teste 2** | **Após reinício completo do processo `pcsx2-qt.exe`** | `Bayern Munich (114)` x `Atletico MG (86)`, `5 min. (code=0)`, `3` subs | **Abriu em ~3,5 s** com elencos reais (`Butt, Lucio, Toni, Podolski` x `Juninho, Diego Tardelli`), escudos corretos e `committed_subs = 3`. |
| **Bypass A — Teste 3 (hot-swap)** | Disparado diretamente da tela de escalação do Teste 2 | `Corinthians (195)` x `Flamengo (89)`, `20 min. (code=3)`, `4` subs | **Trocou instantaneamente** para `Corinthians` (`Felipe, Chicão, André Santos, Dentinho, Ronaldo`) x `Flamengo` (`Bruno, R. Angelim, Léo Moura, Juan, Adriano`) com `committed_subs = 4`. |

---

## 4. O que continua incerto / limitações para a próxima rodada

1. **Seleção de uniforme (1º vs 2º uniforme):** No Teste 1 em campo, o `Boca Juniors` usou seu 1º uniforme e o `Real Madrid` usou seu **2º uniforme** (azul escuro) — herdado do estado `kit_slot = 1` do time visitante no template `Slot 8` (`Figueirense x Botafogo`, onde ambos são alvinegros). É necessário mapear os bytes de seleção de uniforme em `0x005715B6..0x005715BF` (ou criar o template `Slot 8` a partir de times sem choque de cores) antes de usar em produção.
2. **Duração efetiva em tempo real na partida:** `0x008AEF56` foi confirmado como o código de duração no `Menu de Configuração` (`0=5m..5=30m`), mas ainda falta cronometrar em partida real (`5 min.` vs `20 min.`) para comprovar que o motor aplicou o novo valor após o patch PINE (e identificar o campo correspondente após `16 → 31`).
3. **Validação multiplayer Parsec:** Ambos os controles (`Pad1`/`Pad2`) foram testados localmente via bindings duplos `SDL + Keyboard`; o teste com 2 clientes Parsec remotos simultâneos segue pendente.
4. **Arquivo `.p2s` não versionado:** Conforme `.gitignore`, os save states (`*.p2s`) não são enviados ao Git. Um documento/script de geração do template `Slot 8` deve acompanhar a futura implementação oficial.
