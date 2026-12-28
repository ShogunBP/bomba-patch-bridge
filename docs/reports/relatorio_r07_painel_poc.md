# Relatório Técnico — R07: Validação Ponta a Ponta do Painel da PoC

## 1. Ambiente e Escopo

- **Sistema operacional:** Windows 11 Pro (`10.0.26300`), PowerShell `5.1`
- **Repositório:** `ShogunBP/bomba-patch-bridge` — branch `feat/bridge-poc-panel` (base `d9573d4`)
- **Aplicação do placar (somente leitura):** `obs-tournament-bracket` na porta `3000` (nenhum dado ou código alterado)
- **Painel da PoC:** `npm run poc -- --live` em `http://127.0.0.1:3100`
- **Emulador:** PCSX2 `v2.8.2` (`EnablePINE = true`, `PINESlot = 28011`)
- **ROM:** Bomba Patch 2009 8.4 (`SLPM-66374`, CRC `5B8DB9A9`) — ISO preservada
- **Template:** `Slot 8` (`Menu de Configuração`, `screen_id = 16`, `rules_row = 0`, `Figueirense x Botafogo`) — não versionado
- **Navegador de teste:** instância isolada do Google Chrome via CDP (`--user-data-dir` temporário), sem acesso ao perfil pessoal do usuário
- **Screenshots:** armazenados fora do GitHub (em diretório local de scratch) para revisão visual sem versionar dados pessoais

## 2. Testes Automatizados

Executados na branch `feat/bridge-poc-panel` após a correção da validação do Menu Principal:

| Suíte | Comando | Resultado |
| --- | --- | --- |
| Node.js (Bridge + PoC + Bypass) | `npm test` | **11/11 OK** |
| Python (Bypass A + proteções do painel) | `py -3 scripts/test_prepare_match_bypass.py` | **14/14 OK** (+2 novos testes) |
| Python (navegação experimental por menus) | `py -3 scripts/test_prepare_match.py` | **6/6 OK** |

## 3. Problema Real Encontrado e Corrigido

### Menu Principal reporta `screen_id = 0` (e não apenas `31`)

- **Sintoma:** com o PCSX2 parado no **Menu Principal** (`MATCH / M. LEAGUE / LEAGUE / CUP / ...`), `GET /poc/status` e `--panel` recusavam a preparação com `"Volte ao menu principal antes de preparar."`.
- **Causa raiz:** em `SLPM-66374`, após sair da tela inicial/título ou retornar de menus, o **Menu Principal** apresenta `0x003C7CF4` (`screen_id`) = `0` (com `stats_ptr = 0` e `committed_subs = 0`), enquanto `scripts/prepare_match_bypass.py` exigia estritamente `screen_id == 31`.
- **Correção mínima:** em `scripts/prepare_match_bypass.py` (validação `--status` e `panel=True`), passou a aceitar `screen_id in (0, 31)` quando `in_match == False` e `committed_subs == 0`, mantendo bloqueadas as telas de seleção (`2`, `3`, `4`, `16`, `30`), boot (`255`), escalação pré-partida (`31` com `committed_subs >= 3`) e partida ativa (`in_match == True`).
- **Cobertura adicionada:** `test_panel_accepts_main_menu_screen_zero` e `test_panel_rejects_mode_select_screen` em `scripts/test_prepare_match_bypass.py`.

## 4. Validação Funcional do Painel (`http://127.0.0.1:3100`)

| Item | Resultado | Classificação |
| --- | --- | --- |
| Carregamento dos confrontos reais da tabela | **31 confrontos** na API (`16` na `1ª fase`) | **Viável** |
| Escudos e nomes dos participantes (acentuação) | **34/34** imagens carregadas (`brokenImgs: []`); acentos corretos (`Náutico`, `Atlético de Madrid`, `Paraná`) | **Viável** |
| Regras globais (`Regras do campeonato`) | Diálogo abre com durações `5..30` e substituições `3..6`, salva e fecha corretamente | **Viável** |
| Regras individuais por partida | Seleção por jogo ativa `Usar padrão` e persiste no `localStorage` | **Viável** |
| Detecção de conexão com o PCSX2 | Alterna corretamente entre `PCSX2 pronto`, `Atualize para verificar` e `PCSX2 indisponível` | **Viável** |
| Botão `Preparar no PCSX2` + confirmação | Exibe `confirm(...)` com times e regras; após concluir, desabilita botão até clicar em `Atualizar` | **Viável** |
| Transição direta para escalação pré-partida | Confirmada visualmente em todas as preparações, sempre sem kickoff automático | **Viável** |
| Controles `Pad1` e `Pad2` independentes | Validado na tela de escalação (`Pad1` abriu `Config. Manual` / `Substituições`; `Pad2` navegou para `Config. Auto`) | **Viável** |
| Substituição real antes do kickoff | Realizada no `Bayern Munich`: `Gorlitz (22 AT)` ↔ `Podolski (11 AT)` | **Viável** |

## 5. Confrontos Executados pelo Painel (5/5)

Todos os confrontos foram acionados clicando no botão `Preparar no PCSX2` da interface web:

| # | Chave | Confronto | Duração | Substituições | Tempo reportado pelo painel | Tempo total UI | Resultado |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `1:1` | Bayern de Munique × Arsenal | 10 min | 5 | **1.99 s** | 2.27 s | Escalação confirmada (visual OK) |
| 2 | `1:2` | Botafogo × Náutico (clique duplo) | 5 min | 3 | **1.44 s** | 1.65 s | Escalação confirmada (visual OK) |
| 3 | `1:3` | Palmeiras × Boca Juniors | 20 min | 4 | **1.32 s** | 1.99 s | Escalação confirmada |
| 4 | `1:5` | Barcelona × Atlético de Madrid | 10 min | 6 | **2.24 s** | 2.99 s | Escalação confirmada |
| 5 | `1:6` | Real Madrid × Atlético PR | 30 min | 5 | **1.50 s** | 1.99 s | Escalação confirmada (visual OK) |

**Resumo dos tempos (Bypass A via painel):**
- Mínimo: **1.32 s**
- Médio: **1.70 s**
- Máximo: **2.24 s**

## 6. Cenários de Falha Testados

| Cenário | Comportamento observado | Resultado |
| --- | --- | --- |
| PCSX2 fechado | `status`: `PCSX2 indisponível`; `msg`: `Falha ao conectar no PINE 127.0.0.1:28011: [WinError 10061] ...`; botão desabilitado | **Viável** |
| Template `Slot 8` ausente | `status`: `PCSX2 indisponível`; `msg`: `Template ausente: D:\Programas\PCSX2\sstates\SLPM-66374 (5B8DB9A9).08.p2s`; botão desabilitado | **Viável** |
| Partida em andamento (`in_match = True`) | Bloqueio validado por `test_blocks_during_active_match`; em sessão real a preparação foi recusada fora do menu principal com botão desabilitado | **Viável com ressalvas** |
| Preparação repetida na escalação (`screen_id = 31`, `committed_subs >= 3`) | `status`: `PCSX2 indisponível`; `msg`: `Volte ao menu principal antes de preparar.`; botão desabilitado | **Viável** |
| Perda de foco no Windows | Em execução real, `Win32ConfirmDriver._ensure_focus()` abortou com `FocusError: Falha ao confirmar foco na janela do PCSX2` | **Viável** |
| Clique duplo em `Preparar no PCSX2` | Disparou apenas **1** diálogo `confirm` e **1** requisição; `main.inert = true` e `busy = true` bloquearam o segundo clique | **Viável** |
| VM pausada (`vm_status = 1`) — extra | `status`: `PCSX2 indisponível`; `msg`: `Confira o jogo, a versão e a execução da VM.`; botão desabilitado | **Viável** |

## 7. Limitações e Próximos Passos

- **Uniformes:** o painel mantém os seletores herdados do `Slot 8` (`Figueirense x Botafogo`); a conferência visual das cores na escalação continua manual até o mapeamento definitivo dos kits em campo.
- **Retorno ao Menu Principal entre partidas:** para preparar outra partida após uma escalação ou partida encerrada, o operador precisa voltar ao Menu Principal (ou reiniciar a VM). O painel exige explicitamente essa etapa e não sobrescreve a sessão automaticamente.
- **Partida ativa em campo:** neste teste, o kickoff via script foi interrompido por `FocusError`; a recusa de `in_match = True` está coberta em unidade (`test_blocks_during_active_match`), e recomenda-se repetir o clique em `Atualizar` durante uma partida real na próxima sessão com dois clientes Parsec.
- **Parsec multiplayer:** o teste com dois clientes Parsec remotos segue planejado para rodada separada.
- **`POST /prepare`:** permanece desabilitado (`501`) fora do servidor de PoC (`/poc/prepare`).

## 8. Alterações Realizadas no Repositório

- [`scripts/prepare_match_bypass.py`](../../scripts/prepare_match_bypass.py): aceita `screen_id in (0, 31)` com `committed_subs == 0` para o Menu Principal em `--status` e `--panel`.
- [`scripts/test_prepare_match_bypass.py`](../../scripts/test_prepare_match_bypass.py): adiciona `test_panel_accepts_main_menu_screen_zero` e `test_panel_rejects_mode_select_screen`.
- [`docs/reports/relatorio_r07_painel_poc.md`](relatorio_r07_painel_poc.md): este relatório.
