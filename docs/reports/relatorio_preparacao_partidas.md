# Relatório técnico — Pré-configuração automática de partidas (`feat/match-preparation-investigation`)

**Projeto:** `bomba-patch-bridge` (PCSX2 v2.8.2 + Bomba Patch 2009 8.4 / `SLPM-66374` / CRC `5B8DB9A9`)  
**Branch:** `feat/match-preparation-investigation`  
**Escopo:** Investigação e implementação experimental da pré-configuração automática de partidas (times Casa/Fora, duração, substituições, navegação pelos menus e parada na tela de escalação sem iniciar a partida).

---

## 1. Escolha arquitetural: PINE IPC (somente-leitura) + Simulação de Entrada (`SendInput`)

Conforme recomendado em `docs/windows-investigation.md`, comparou-se escrita direta de memória vs. navegação guiada por leitura PINE + entrada simulada:

- **Por que não escrever diretamente em memória:** As telas de seleção (`Selecionar Time`, `Selecionar Uniforme`, `Menu de Configuração`) mantêm estruturas de UI e overlays dinâmicos separados da struct estática `0x005715B0`. Escrever apenas os IDs sem percorrer as telas pode causar dessincronia de escudos/uniformes ou exceções da VM.
- **Abordagem escolhida (`scripts/prepare_match.py` + `src/experimental/prepare.js`):**
  1. **PINE IPC somente-leitura (`127.0.0.1:28011`)** lê o estado exato da tela (`0x003C7CF4`), verifica que não há partida ativa (`0x003CA3F8 == 0`), valida a cada transição os IDs dos times (`0x005715B0`, `0x005715B2`) e lê em tempo real o cursor/valor das regras (`0x008AEC06`, `0x008AEF56`, `0x005715C3`).
  2. **Simulação de controle (`SendInput`)** envia comandos direcionais e de confirmação (`Círculo` = confirmar em `SLPM-66374`) com elevação de janela (`SetWindowPos` `TOPMOST`/`NOTOPMOST` + `SetForegroundWindow`).
  3. **Endpoint de produção preservado:** `POST /prepare` em `src/server.js` continua retornando HTTP `501` (`PREPARATION_UNVERIFIED`), mantendo o adaptador experimental isolado em `src/experimental/prepare.js`.

---

## 2. Mapeamento completo de telas, times e regras (EE RAM)

### 2.1 Máquina de estados de tela (`0x003C7CF4`, `uint32` LE)

| `screen_id` | Tela no jogo | Ação / Transição |
| --- | --- | --- |
| `255` / `0` | Boot / Option File / Intro Galvão Bueno | `Círculo` + `Start` até alcançar Menu Principal / `Seleção de Modo` |
| `31` *(com `stats_ptr == 0` e `0x005715C3 == 0`)* | Menu Principal (`MATCH` selecionado por padrão) | `Círculo` → `Seleção de Modo` (`2`) |
| `2` | `Seleção de Modo` (`Amistoso` selecionado por padrão) | `Círculo` → `Configuração do Jogador` (`4`) |
| `4` | `Configuração do Jogador` (`OK` selecionado por padrão) | `Círculo` → `Selecionar Time` (`3`) |
| `3` | `Selecionar Time` (Pad1 seleciona **HOME** e em seguida **AWAY**) | Navega na grade `Clube` (`leagueRow`, `leagueCol`, `index`) → `Selecionar Uniforme` (`30`) |
| `30` | `Selecionar Uniforme` | Valida `0x005715B0 == home.id` e `0x005715B2 == away.id`; `Círculo` → `Menu de Configuração` (`16`) |
| `16` | `Menu de Configuração` | Ajusta substituições e duração; `2× Círculo` → `Escalação Pré-Partida` (`31`) |
| `31` *(com `stats_ptr == 0` e `0x005715C3 >= 3`)* | **Escalação Pré-Partida (`Iniciar partida` / `Config. rápida`)** | **PARADA OBRIGATÓRIA** (nunca envia kickoff) |

### 2.2 Tabela de times e endereços validados

- **Tabela mestra de times em EE RAM:** `0x003C00C0 + team_id * 16` (`uint32 *name`, `uint32 *abbr`, flags).
- **Todos os 32 times do torneio** (`D:\Projetos\Pessoal\Tabela\tabela.txt`) foram mapeados com aliases em `src/teams.js` (ex.: `"Bayern de Munique"` → `"Bayern Munich"` ID `114`; `"Atlético Mineiro"` → `"Atletico MG"` ID `86`; `"Inter de Milão"` → `"Inter Milan"` ID `123`; `"Paraná"` → `"Parana Clube"` ID `180`).
- **Endereços de verificação:**
  - `0x005715B0` (`uint16` LE): `Home Team ID`
  - `0x005715B2` (`uint16` LE): `Away Team ID`
  - `0x008AEC06` (`uint8`, válido em `screen_id == 16`): `Nº máx. de substituições` (`3`, `4`, `5`, `6`)
  - `0x008AEF56` (`uint8`, válido em `screen_id == 16`): `Duração da Partida` (`0 = 5 min.`, `1 = 10 min.`, `2 = 15 min.`, `3 = 20 min.`, `4 = 25 min.`, `5 = 30 min.`)
  - `0x005715C3` (`uint8`, válido em `screen_id == 31`): `Substituições` confirmadas na entrada da tela de escalação.

> **Detalhe crítico de navegação descoberto nos testes:** Ao entrar em `Menu de Configuração`, o cursor inicia no cabeçalho `"Para opções de formação"`. Como o item `"Gol Fora"` fica desabilitado no modo Amistoso, são necessários **6× Down** para alcançar `"Nº máx. de substituições"` e **+2× Down** para `"Duração da Partida"`. Ao pressionar `Círculo` sobre qualquer linha de opção, o cursor volta ao topo (`"Para opções de formação"`), exigindo um segundo `Círculo` para avançar à tela de escalação.

---

## 3. Evidências de validação real no Windows (3 confrontos distintos + reinício do emulador)

Todos os testes foram executados via `executeExperimentalPrepare` (`src/experimental/prepare.js`) contra uma instância recém-iniciada do `pcsx2-qt.exe` (`v2.8.2`), com **reinício completo do processo** entre cada confronto:

| Teste | Fixture / Lados | Duração | Substituições | Resultado observado |
| --- | --- | --- | --- | --- |
| **Confronto 1** | `Bayern de Munique` (`114`) vs `Atlético Mineiro` (`86`) | `15 min.` (`code=2`) | `5` | `PREPARED_PRE_MATCH`, `screen_id=31`, `in_match=false`, `auto_kickoff=false` |
| **Confronto 2 (lados invertidos)** | `Atlético Mineiro` (`86`) vs `Bayern de Munique` (`114`) | `5 min.` (`code=0`) | `3` | `PREPARED_PRE_MATCH`, `screen_id=31`, `in_match=false`, tela `Atletico MG x Bayern Munich` confirmada visualmente |
| **Confronto 3 (outras ligas)** | `Boca Juniors` (`191`, Liga 6) vs `Real Madrid` (`179`, Liga 5) | `20 min.` (`code=3`) | `4` | `PREPARED_PRE_MATCH`, `screen_id=31`, `in_match=false`, tela `Boca Juniors x Real Madrid` confirmada visualmente |

---

## 4. Limitações e pendências conhecidas

1. **Dependência de bindings de teclado em `[Pad1]` durante a navegação:** O driver `scripts/prepare_match.py` envia `SendInput` de teclado (`W/A/S/D/X/Z/3`). Em produção, o `PCSX2.ini` deve combinar `SDL-0/... & Keyboard/...` (ou trocar perfil via `inputprofiles/`) para que o controle do participante e o teclado de preparação coexistam sem sobrescrever `Pad1 = SDL-0`.
2. **Retorno a partir da tela de escalação:** Pressionar `Cruz` (`Z`) na tela de escalação não retorna ao `Menu de Configuração`. Para cancelar ou preparar uma nova partida após chegar à escalação, recomenda-se reiniciar a VM limpa do PCSX2.
3. **Atribuição multiplayer P1/P2 via Parsec:** Continua dependente de teste com 2 clientes Parsec conectados simultaneamente (próxima etapa com `scripts/diagnostico_controles_r04.py`).
4. **Duração confirmada após sair do `Menu de Configuração`:** O valor de substituições é verificado pós-confirmação em `0x005715C3`; a duração é validada em tempo real em `0x008AEF56` imediatamente antes de confirmar `Para opções de formação`.

---

## 5. Revisão de segurança, desambiguação e testes automatizados (pós-5844888)

### 5.1 Eliminação da ambiguidade do `screen_id = 31`

O valor `0x003C7CF4 == 31` ocorre no Menu Principal, na Escalação Pré-Partida e em Partida Ativa. Para impedir que uma reexecução na tela de escalação envie `Círculo` (iniciando a partida), a função `run_prepare` passou a combinar três sinais independentes:

| Estado | `0x003C7CF4` (`screen_id`) | `0x003CA3F8` (`stats_ptr`) | `0x005715C3` (`committed_subs`) | Ação permitida |
| --- | --- | --- | --- | --- |
| **Menu Principal** | `31` | `0` | `0` | Avança com `Círculo` para `Seleção de Modo` (`2`) |
| **Escalação Pré-Partida** | `31` | `0` | `>= 3` (`3..6`) | **ABORTA imediatamente** sem enviar teclas (`is_pre_match_formation`) |
| **Partida Ativa** | `31` | `!= 0` (`0x00C80250`) | `>= 3` | **ABORTA imediatamente** sem enviar teclas (`in_match`) |

### 5.2 Verificações de foco, `SendInput` e cursores entre comandos críticos

- **Confirmação de foco (`Win32InputDriver.ensure_focus`):** Após elevar a janela (`SetWindowPos` `TOPMOST`/`NOTOPMOST` + `SetForegroundWindow`), valida `GetForegroundWindow() == hwnd` antes e durante cada par `KEY_DOWN`/`KEY_UP`. Caso falhe, lança `FocusError` e aborta.
- **Retorno do `SendInput`:** Verifica `sent == 1` em cada evento Win32; se `sent != 1`, lança `InputError` com `GetLastError()` e aborta.
- **Verificação de estado entre comandos:**
  - `assert_safe_to_continue` valida `vm_status == 0`, `in_match == False`, `not is_pre_match_formation` e `screen_id == expected_screen` antes de cada transição crítica.
  - Em `Menu de Configuração` (`screen_id == 16`), lê `0x008AE060` (`rules_row`) e exige `rules_row == 7` antes de ajustar substituições, `rules_row == 9` antes de ajustar duração e `rules_row == 0` antes do `Círculo` final.

### 5.3 Coexistência de bindings de teclado com controles dos jogadores (`MultiKey`)

Validou-se no `PCSX2 v2.8.2` (que utiliza `SimpleIni` com `a_bMultiKey = true`) que chaves duplicadas em `[Pad1]` e `[Pad2]` do `PCSX2.ini` funcionam simultaneamente sem conflito e sem avisos no `emulog.txt`:

```ini
[Pad1]
Up = SDL-0/DPadUp
Up = Keyboard/W
Circle = SDL-0/FaceEast
Circle = Keyboard/X
Cross = SDL-0/FaceSouth
Cross = Keyboard/Z
```

Assim, o participante continua usando seu controle `SDL-0` / `SDL-1` (físico ou via Parsec) normalmente, enquanto o driver `SendInput` opera pelo teclado sem sobrescrever nem desconectar os controles dos jogadores.

### 5.4 Suíte de testes automatizados (`scripts/test_prepare_match.py`) e revalidação real

- **Testes simulados (`py -3 scripts\test_prepare_match.py`):** **6/6 passaram**:
  1. `test_1_abort_when_started_at_pre_match_formation` (0 teclas enviadas)
  2. `test_2_abort_on_focus_loss` (`FocusError`)
  3. `test_3_abort_on_lost_button_sendinput_zero` (`InputError`)
  4. `test_4_abort_on_unexpected_screen_transition` (`UnexpectedStateError`)
  5. `test_5_abort_on_timeout` (`TimeoutError`)
  6. `test_6_abort_when_active_match_detected` (`UnexpectedStateError`, 0 teclas enviadas)
- **Testes reais no `PCSX2 v2.8.2` (com bindings duplos `SDL-0 + Keyboard`):**
  - Preparação completa `Bayern de Munique` (`114`) x `Atlético Mineiro` (`86`), `15 min.`, `5` substituições → `PREPARED_PRE_MATCH`, parado na escalação.
  - **Reexecução imediata na tela de escalação:** abortou instantaneamente com `UnexpectedStateError: Abortado: jogo já está na tela de escalação pré-partida (nunca envia confirmação de início)` e permaneceu na tela de escalação sem iniciar a partida.
  - `POST /prepare` em `src/server.js` permanece retornando HTTP `501`.
