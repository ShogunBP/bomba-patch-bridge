# Relatório técnico — segunda rodada de investigação no host Windows (R02C, R03 e R04)

**Projeto:** Automação do Campeonato Bomba Patch  
**Destinatário:** Head Técnico (planejamento, revisão arquitetural e coordenação)  
**Escopo executado:** Verificação de acesso nativo ao Windows host; R02C — validação prática do PINE IPC; R03 — investigação diferencial e PoC de leitura do placar em tempo real; R04 — diagnóstico preliminar do Parsec e enumeração SDL3/XInput  
**Datas de execução:** 22/12/2026 e 24/12/2026  

---

## 1. Resumo executivo e matriz de classificação

Todas as limitações de sandbox Linux das rodadas anteriores (R01, R02 e R02B) foram superadas. Os testes desta rodada foram executados **diretamente na sessão interativa (`Session ID 1`) do Windows 11 Pro host**, com acesso nativo ao processo `pcsx2-qt.exe`, à pilha TCP loopback (`127.0.0.1:28011`), ao Depurador do PCSX2, às APIs Win32 (`VirtualQueryEx`, `ReadProcessMemory`, UIAutomation, `SendInput`), à `SDL3.dll` do emulador e à `XInput1_4.dll` do sistema.

| Frente / Componente | Classificação | Síntese técnica |
| --- | --- | --- |
| **Acesso nativo ao host Windows** | **Viável** | Execução nativa confirmada em `Windows 11 Pro` (`10.0.26300`), PowerShell `5.1`, Python `3.14.2`, controle de janelas/processos e rede local. |
| **R02C — Comunicação PINE IPC (metadados e estados da VM)** | **Viável** | Porta TCP `127.0.0.1:28011` validada nos estados `Shutdown` (sem jogo), `Running`, `Paused`, retomado e após reinício do emulador. |
| **R02C — Leitura de memória EE via PINE (`Read8/16/32/64`)** | **Viável** | Leituras conferidas byte a byte com o Depurador do PCSX2 (`0x00100008` e `0x00139AE8`). Dump completo de 31 MB da RAM EE em `~0,74 s` sem queda de FPS. |
| **R03 — Leitura do placar em tempo real via PINE (`SLPM-66374` / CRC `5B8DB9A9`)** | **Viável** | Isolados os endereços estáticos em `.bss` `0x005CDA1C` (`uint16` Casa) e `0x005CDA1E` (`uint16` Fora), invariantes na virada para o 2º tempo, em nova partida com outros times e após reinício completo do PCSX2. PoC funcional entregue (`poc_placar_pine.py`). |
| **R03 — Uso de endereços do HUD (`0x00C8E674`/`78`) como placar dos times** | **Viável com ressalvas** | A estrutura dinâmica apontada por `*(0x003CA45C)` fornece o cronômetro (`MM:SS`) e o tempo (`1ºT`/`2ºT`) com precisão de segundo, mas **inverte os lados do placar no 2º tempo** junto com os escudos na tela. Não deve ser usada sem compensar o lado, devendo-se priorizar `0x005CDA1C`/`0x005CDA1E`. |
| **R03 — Leitura direta via memória virtual do processo Windows (`ReadProcessMemory` / Cheat Engine)** | **Não viável** *(como estratégia primária sem PINE)* | Comprovado empiricamente que o base address 64-bit do `EEmem` (`Fastmem`) muda a cada reinício de `pcsx2-qt.exe` (ex.: `0x0000020263F50000` → `0x000001CECD240000`, deslocamento de ~209 GB por ASLR) e cria 5 espelhos virtuais simultâneos. O PINE IPC abstrai o ASLR nativamente. |
| **R03 — Fluxo de saída `Abandonar a partida` na ISO atual** | **Viável com ressalvas** | Registrada uma exceção da VM (`TLB Miss` → `R5900 Exception: Jump to unaligned address (PC: 0x20cd01e1)`) ao acionar `Abandonar a partida` após sessão oriunda de savestate. Recomenda-se validar repetição em boot limpo e prever reset limpo da VM entre partidas do campeonato. |
| **R04 — Parsec + enumeração SDL3/XInput + PIN de 3 botões (1 controle local)** | **Viável com ressalvas** | Parsec `150-105c` e `Parsec Virtual USB Adapter 0.3.10.0` confirmados e ativos. `Xbox Series X Controller` enumerado ao vivo em `XInput-0` e `SDL3 3.4.12` (`SDL-0`, `path="XInput#0"`, `serial=null`). `Pad2` está `None` no `PCSX2.ini` e precisará ser mapeado para `SDL-1`. |
| **R04 — Sessão multiplayer simultânea com 2 controles virtuais Parsec** | **Em investigação** | Depende de sessão ativa com 2 participantes remotos conectados via Parsec para validar ordem de alocação `XInput#0..3` / `SDL-0..3`, reconexão e colisão com controle físico local do host. |
| **Seleção automática de times, leitura de atletas/eventos individuais e integração OBS/Discord/Node.js** | **A investigar** | Fora do escopo prático desta etapa; estruturas adjacentes de estatísticas (`*(0x003CA3F8)`) já oferecem ponto de partida sólido para as próximas rodadas. |

---

## 2. Ambiente de execução confirmado e evidências no Windows host

### 2.1 Identificação do host e sessão

Diferentemente do agente anterior (que operava em kernel Linux isolado), todos os comandos desta rodada executaram nativamente sobre o sistema operacional do host:

- **Host / Usuário:** `Windows 11 Pro` (sessão interativa local)
- **Sistema Operacional:** `Microsoft Windows 11 Pro` — versão `10.0.26300`, Build `26300`, `64 bits`
- **Sessão Windows:** `console`, `Session ID = 1`, estado `Ativo` (confirmado via `query user` e `SI = 1` nos objetos `System.Diagnostics.Process`)
- **Shell:** Windows PowerShell `5.1.26100.10248` (`PSEdition = Desktop`)
- **Python no host:** `Python 3.14.2` (`py -3` e `python` funcionais em 64 bits)
- **Hardware (confirmado via host e `emulog.txt`):** CPU `AMD Ryzen 7 5800X 8-Core` (16 threads), `32.682 MB` RAM física, GPU `NVIDIA GeForce RTX 3070` (driver `32.0.16.2147`, renderizador `Direct3D 12`)

### 2.2 Softwares do ecossistema instalados no host

Inventário obtido via Registro do Windows (`HKLM`/`HKCU\...\Uninstall`), serviços (`Get-Service`) e processos ativos (`Get-Process`):

| Software / Componente | Versão confirmada | Caminho / Estado |
| --- | --- | --- |
| **PCSX2** (portátil) | `v2.8.2` | `D:\Programas\PCSX2\pcsx2-qt.exe` (`portable.txt` presente) |
| **SDL3** (embutida no PCSX2) | `3.4.12` (`3004012`) | `D:\Programas\PCSX2\SDL3.dll` |
| **Parsec** | `150-105c` (`release19`, Service `13`, Loader `17`) | `C:\Program Files\Parsec\parsecd.exe`; serviço Windows `Parsec` = `Running` (`Automatic`) |
| **Parsec Virtual USB Adapter Driver** | `0.3.10.0` | `C:\Program Files\Parsec Virtual USB Adapter Driver` (PnP `ROOT\USB\0000`, `Status = OK`) |
| **Parsec Virtual Display Driver** | `0.45.0.0` | `C:\Program Files\Parsec Virtual Display Driver` (PnP `ROOT\DISPLAY\0000`, `Status = OK`) |
| **OBS Studio** | `32.2.2` | `C:\Program Files (x86)\obs-studio\` |
| **Discord** | `1.0.9275` | `%LOCALAPPDATA%\Discord\app-1.0.9275\Discord.exe` (em execução, `SI = 1`) |
| **Cheat Engine** | Não instalado | Não encontrado no Registro nem em `C:\` / `D:\Programas`; substituído com vantagem pelo Depurador nativo do PCSX2 + varredura diferencial de 32 MB via PINE IPC. |

### 2.3 Localização real dos artefatos prévios e integridade da ROM

- Os arquivos produzidos na rodada anterior (`investigacao_pine_probe.py` e `relatorio_primeira_rodada_r01_r02.md`) encontravam-se no diretório do projeto (`d:\Projetos\Pessoal\Campeonato\`), e não dentro de `D:\Programas\PCSX2\`. Ambos foram preservados sem modificação.
- **ROM:** `D:\Programas\PCSX2\roms\Bomba Patch 2009 8.4.iso` — tamanho `1.833.893.888` bytes, `LastWriteTime = 21/04/2026 11:41:03`, intacta (nenhuma escrita ou cópia realizada).
- **Backup original do INI:** `D:\Programas\PCSX2\inis\PCSX2.ini.before-pine-2026-12-22.bak` preservado com hash SHA-256 original `21E790B05494D3CD358843B047E41FF1F4370A80DE7D6B57A24549543D503BBC`.

---

## 3. Comandos executados (principais)

```powershell
# 1. Verificação de ambiente, processos e portas TCP no Windows host
$PSVersionTable; [System.Environment]::OSVersion; whoami; hostname
query user
Get-Process pcsx2*, parsec*, obs*, Discord* | Select-Object Id, Name, SI, MainWindowTitle, StartTime
Get-Service *parsec*
Get-NetTCPConnection -LocalPort 28011 -State Listen

# 2. Validação da configuração PINE e hashes
Set-Location 'D:\Programas\PCSX2'
Get-FileHash '.\inis\PCSX2.ini', '.\inis\PCSX2.ini.before-pine-2026-12-22.bak' -Algorithm SHA256
Select-String -Path '.\inis\PCSX2.ini' -Pattern 'EnablePINE|PINESlot'
Select-String -Path '.\logs\emulog.txt' -Pattern 'PINE|PCSX2 v|ELF|SLPM|CRC'

# 3. Execução da sonda PINE (estados: sem jogo, Running, Paused, Resumed e leituras de memória)
py -3 'd:\Projetos\Pessoal\Campeonato\investigacao_pine_probe.py' --host 127.0.0.1 --port 28011
py -3 'd:\Projetos\Pessoal\Campeonato\investigacao_pine_probe.py' --host 127.0.0.1 --port 28011 --read8 0x00100008 --read16 0x00100008 --read32 0x00100008 --read64 0x00100008
py -3 'd:\Projetos\Pessoal\Campeonato\investigacao_pine_probe.py' --host 127.0.0.1 --port 28011 --read32 0x00139AE8

# 4. Prova de conceito de leitura de placar em tempo real (R03)
py -3 'd:\Projetos\Pessoal\Campeonato\poc_placar_pine.py' --host 127.0.0.1 --port 28011
py -3 'd:\Projetos\Pessoal\Campeonato\poc_placar_pine.py' --host 127.0.0.1 --port 28011 --json

# 5. Inventário de Parsec, PnP, XInput e SDL3 (R04)
Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' | Where-Object { $_.DisplayName -match 'Parsec|OBS|Discord' }
Get-PnpDevice | Where-Object { $_.FriendlyName -match 'jogo|controle|Xbox|Parsec|Gamepad' }
py -3 'd:\Projetos\Pessoal\Campeonato\diagnostico_controles_r04.py'
```

---

## 4. Resultados da R02C — Validação prática do PINE IPC

### 4.1 Causa da ausência inicial da porta 28011 e ativação

No início da sessão em 22/12/2026, havia uma instância `pcsx2-qt.exe` (`PID 15696`, iniciada às `14:54:47`) aberta **antes** da gravação de `EnablePINE = true` no `PCSX2.ini` (`14:59:19`). Como o PCSX2 não recarrega `EnablePINE` sem reinicialização ou aplicação explícita nas configurações, a porta `28011` ainda não estava aberta. Assim que o processo anterior foi encerrado e uma nova instância foi aberta com `EnablePINE = true` e `PINESlot = 28011`, o socket TCP entrou imediatamente em `Listen` em `127.0.0.1:28011`:

```text
LocalAddress  : 127.0.0.1
LocalPort     : 28011
State         : Listen
OwningProcess : 15496
```

E o `D:\Programas\PCSX2\logs\emulog.txt` passou a registrar cada transação do cliente PINE:

```text
[    0,0270] PCSX2 v2.8.2
[    0,6264]   Name: ワールドサッカーウイニングイレブン10
[    0,6264]   Serial: SLPM-66374
[    0,6264]   Version: 1.02
[    0,6264]   CRC: 5B8DB9A9
[    1,9865] ELF Loading: cdrom0:\SLPM_663.74;1, Game CRC = 5B8DB9A9, EntryPoint = 0x00100008
[    3,4466] ELF cdrom0:\SLPM_663.74;1 with entry point at 0x00100008 is executing.
[    8,6757] PINE: New client with FD 6232 connected.
[    8,6760] PINE: Client disconnected.
```

### 4.2 Saídas reais da sonda PINE por estado da VM

#### Estado A — PCSX2 aberto sem ROM carregada (`Shutdown`)

```text
PINE probe: alvo=127.0.0.1:28011 somente-leitura=true
version: OK (0x00) PCSX2 v2.8.2
title: ERRO PCSX2 respondeu IPC_FAIL (0xFF)
serial: ERRO PCSX2 respondeu IPC_FAIL (0xFF)
crc: ERRO PCSX2 respondeu IPC_FAIL (0xFF)
game_version: ERRO PCSX2 respondeu IPC_FAIL (0xFF)
status: OK (0x00) 2 (Shutdown)
ExitCode: 3
```

*Análise:* Comportamento 100% fiel à especificação de `PINE.cpp` na tag `v2.8.2`: sem VM ativa, `MsgVersion` e `MsgStatus` (`2 = Shutdown`) respondem `IPC_OK`, enquanto metadados dependentes de VM respondem `IPC_FAIL (0xFF)`.

#### Estado B — ROM carregada e em execução (`Running`) + leitura de endereços validados no Depurador

Aberto o **Depurador do PCSX2** (`Menu Debug → Abrir Debugger`, janela `Depurador do PCSX2` / `DebuggerWindow`), verificou-se:
1. Na aba **Memória** em `0x00100000..0x0010000F`: `00 00 00 00 00 00 00 00 28 0C 00 70 28 14 00 70` (onde `0x00100008` é o `EntryPoint` do ELF `SLPM_663.74;1`, contendo as instruções MIPS R5900 `0x70000C28` e `0x70001428`).
2. Na aba **Disassembly** em `0x00139AE8`: bytes `0C0517C8` (`jal z_un_00145f20`, em little-endian `c8 17 05 0c`).

Saída da sonda com a VM em **Running (`0`)**:

```text
PINE probe: alvo=127.0.0.1:28011 somente-leitura=true
version: OK (0x00) PCSX2 v2.8.2
title: OK (0x00) ワールドサッカーウイニングイレブン10
serial: OK (0x00) SLPM-66374
crc: OK (0x00) 5b8db9a9
game_version: OK (0x00) 1.02
status: OK (0x00) 0 (Running)
read8 0x00100008: OK (0x00) uint8=40 raw=28
read16 0x00100008: OK (0x00) uint16=3112 raw=28 0c
read32 0x00100008: OK (0x00) uint32=1879051304 raw=28 0c 00 70
read64 0x00100008: OK (0x00) uint64=8070472696158227496 raw=28 0c 00 70 28 14 00 70
ExitCode: 0
```

E para `0x00139AE8` em **Running (`0`)**:

```text
read32 0x00139AE8: OK (0x00) uint32=201660360 raw=c8 17 05 0c
ExitCode: 0
```

#### Estado C — Jogo pausado (`Paused`) e retomado (`Running`)

Com o jogo pausado (`TogglePause = Space`, status bar exibindo `Pausado`):

```text
PINE probe: alvo=127.0.0.1:28011 somente-leitura=true
version: OK (0x00) PCSX2 v2.8.2
title: OK (0x00) ワールドサッカーウイニングイレブン10
serial: OK (0x00) SLPM-66374
crc: OK (0x00) 5b8db9a9
game_version: OK (0x00) 1.02
status: OK (0x00) 1 (Paused)
read8 0x00100008: OK (0x00) uint8=40 raw=28
read16 0x00100008: OK (0x00) uint16=3112 raw=28 0c
read32 0x00100008: OK (0x00) uint32=1879051304 raw=28 0c 00 70
read64 0x00100008: OK (0x00) uint64=8070472696158227496 raw=28 0c 00 70 28 14 00 70
```

Ao retomar a execução (`Executar` / `Space`), `status` retornou imediatamente a `0 (Running)`. Após fechar e reabrir o PCSX2, todas as respostas permaneceram idênticas.

> **Nota técnica sobre `investigacao_pine_probe.py` (bug identificado na sonda prévia):** Na linha 200 do script produzido na rodada anterior consta `if read_requested and (args.required_read or not read_ok): return 4`. Essa expressão booleana faz o script retornar código `4` sempre que `--required-read` é passado na linha de comando, mesmo quando todas as leituras têm `read_ok == True` (o correto seria `not read_ok`). O arquivo original foi preservado conforme as regras, e a PoC nova (`poc_placar_pine.py`) trata erros e códigos de retorno corretamente.

---

## 5. Resultados da R03 — Investigação diferencial do placar na memória

### 5.1 Metodologia experimental aplicada

Para evitar falsos positivos ou coincidências numéricas, implementou-se uma ferramenta somente-leitura de captura em lote via `OP_READ64` do PINE (`32.505.856` bytes, cobrindo toda a RAM de usuário do Emotion Engine `0x00100000..0x02000000` em `~0,74 s` por snapshot) e varredura diferencial (`uint8`, `uint16` e `uint32`) ao longo de **11 snapshots reais** distribuídos em duas partidas distintas e um reinício completo do processo Windows:

1. **Boot / Menus fora de partida** (`test_boot.bin`)
2. **Partida 1 (`Figueirense` [Casa] x `Sport Recife` [Fora]):**
   - `0 x 0` antes do apito inicial (`1st 00:00`, `snap_0x0_a.bin`)
   - `0 x 0` com bola em jogo (`1st 00:00+`, `snap_0x0_b.bin`)
   - `0 x 0` aos 18 minutos (`1st 18:24`, `snap_0x0_c.bin`) — eliminou contadores de tempo, frames, stamina e coordenadas
   - `1 x 0` durante replay do 1º gol (`snap_1x0.bin`) — `169` candidatos `uint32`
   - `1 x 0` na saída de bola (`1st 19:17`, `snap_1x0_live.bin`) — reduziu para `61` candidatos `uint32`
   - `1 x 0` em bola rolando (`1st 23:20`, `snap_2x0_live.bin`) — reduziu para `46` candidatos `uint32`
   - `2 x 0` no fim do 1º tempo (`1st Losstime 44:59`, `snap_user_2x0.bin`) — reduziu para **apenas 5** candidatos `uint32`
   - `2 x 0` no início do **2º tempo** (`2nd 00:00`, `snap_user_2x0_2nd.bin`, momento em que o HUD visual da tela inverteu os escudos para `0 - 2`!) — reduziu para **apenas 3** candidatos invariantes por time
   - `2 x 1` aos `06:10` do **2º tempo** (`1 - 2` no HUD invertido, `snap_user_2x1.bin`) — isolou o endereço exato do time Visitante (`FORA`) e revelou o tipo exato de 16 bits (`uint16[2]`)
3. **Partida 2 após reinício limpo sem savestate (`São Paulo` [Casa, clube] x `Escócia` [Fora, seleção]):**
   - `0 x 0` em `1st 00:05` — validou reset limpo para `0 x 0` com equipes de categorias diferentes
   - `1 x 0` em `1st 05:48` (`snap_sp_esc_1x0.bin`) — validou incremento em tempo real pela PoC `poc_placar_pine.py`
4. **Reinício completo do processo Windows `pcsx2-qt.exe` (`PID 32092` → `PID 30628`)** — validou persistência dos endereços EE e deslocamento ASLR no Windows.

### 5.2 Descoberta crítica na virada de tempo (1ºT → 2ºT)

No Winning Eleven 10 / Bomba Patch 2009 8.4, **o placar gráfico no canto superior direito da tela troca os escudos de posição no intervalo** para refletir o lado do gramado que cada equipe defende no 2º tempo:
- No 1º tempo (`Figueirense 2 x 0 Sport`), o topo da tela exibia `[Figueirense] 2 - 0 [Sport]`.
- Na virada para o 2º tempo (`2nd 00:00`), o topo da tela passou a exibir `[Sport] 0 - 2 [Figueirense]`.

A captura em `2nd 00:00` provou que o endereço do HUD (`0x00C8E674`/`0x00C8E678`) **também inverteu de `2, 0` para `0, 2`**, enquanto a estrutura estática da partida em `.bss` (`0x005CDA1C` / `0x005CDA1E`) **permaneceu invariante (`Casa = 2`, `Fora = 0`, e depois `Casa = 2`, `Fora = 1`)**. Essa verificação impediu um erro grave de inversão de placar no 2º tempo.

### 5.3 Endereços encontrados, tipos de dados e estruturas/ponteiros

Foram identificadas e decodificadas **três estruturas complementares** na memória EE do PS2 para esta ROM (`SLPM-66374`, CRC `5B8DB9A9`):

#### A. Estrutura Estática Principal do Placar em `.bss` (**FONTE PRIMÁRIA RECOMENDADA**)

| Endereço EE (PINE) | Tipo de dado | Significado | Comportamento validado |
| --- | --- | --- | --- |
| **`0x005CDA1C`** | `uint16` (little-endian, 2 bytes) | **Gols do Time CASA** | `0` → `1` → `2` (Partida 1); `0` → `1` (Partida 2). **Não inverte** no 2º tempo. |
| **`0x005CDA1E`** | `uint16` (little-endian, 2 bytes) | **Gols do Time FORA** | `0` (8 snapshots) → `1` (gol do Sport no 2ºT); `0` (Partida 2). **Não inverte** no 2º tempo. |

**Evidência estrutural e de compilação (MIPS R5900):**
- Quando o placar era `2 x 0`, os 4 bytes em `0x005CDA1C..0x005CDA1F` eram `02 00 00 00`. Assim que o visitante marcou (`2 x 1`), os 4 bytes tornaram-se `02 00 01 00` (`uint32 = 0x00010002`), demonstrando que Casa e Fora formam um par contíguo `uint16_t score[2]` de 2 bytes cada.
- O disassembly do segmento `.text` (`PC = 0x003261FC`: `lui a1, 0x005D; addiu a1, a1, -0x262C` → `0x005CD9D4`, e `PC = 0x00326228..30` passando a tabela estática `.data` `0x0039A3D0`) confirmou **19 ponteiros estáticos compilados no ELF** (como `0x0039A3E4 -> 0x005CDA1C`, `0x0039A3F0 -> 0x005CDA1C` e `0x0039A3D8 -> 0x005CD9D4`, onde `+0x48 = 0x005CDA1C` e `+0x4A = 0x005CDA1E`).

#### B. Ponteiro Estático de Estado / Tabela Dinâmica de Estatísticas (`0x003CA3F8`)

| Endereço / Offset | Tipo de dado | Significado | Valores observados |
| --- | --- | --- | --- |
| **`0x003CA3F8`** | `uint32` (ponteiro EE) | **Ponteiro para Tabela de Estatísticas da Partida** | `0x00000000` no boot/menus; `0x00C80250` durante partida ativa (serve como detector confiável de `in_match`). |
| `*(0x003CA3F8) + 0x000` | `uint32` LE | Gols totais CASA | `0` → `1` → `2` (invariante no 2ºT) |
| `*(0x003CA3F8) + 0x008` | `uint32` LE | Gols no 1º tempo CASA | `2` |
| `*(0x003CA3F8) + 0x00E` | `uint16` LE | Finalizações totais CASA | `9` |
| `*(0x003CA3F8) + 0x012` | `uint16` LE | Finalizações no alvo CASA | `5` → `6` |
| `*(0x003CA3F8) + 0x2F6` / `+0x2FC` | `uint16` / `uint32` LE | Gols FORA na tabela de estatísticas | `0` → `1` (`0x00C80546` / `0x00C8054C`) |

#### C. Ponteiro Estático do HUD / Cronômetro da Partida (`0x003CA45C`)

| Endereço / Offset | Tipo de dado | Significado | Valores validados contra a tela |
| --- | --- | --- | --- |
| **`0x003CA45C`** | `uint32` (ponteiro EE) | **Ponteiro para Estrutura do HUD** | `0x00000000` no boot/menus; `0x00C8E600` durante partida ativa. |
| `*(0x003CA45C) + 0x74` | `uint16` LE | Placar no escudo **esquerdo** do HUD | `1ºT`: Casa (`1`, `2`); `2ºT`: Fora (`0`, `1`) — **inverte no intervalo!** |
| `*(0x003CA45C) + 0x78` | `uint16` LE | Placar no escudo **direito** do HUD | `1ºT`: Fora (`0`); `2ºT`: Casa (`2`) — **inverte no intervalo!** |
| `*(0x003CA45C) + 0x7C` | `uint16` LE | **Minutos** do cronômetro | `19` (`19:17`), `44` (`44:59` Losstime), `0` (`00:05`), `5` (`05:48`), `6` (`06:10`) |
| `*(0x003CA45C) + 0x80` | `uint16` LE | **Segundos** do cronômetro | `17` (`19:17`), `59` (`44:59`), `5` (`00:05`), `48` (`05:48`), `10` (`06:10`) |
| `*(0x003CA45C) + 0x84` | `uint16` LE | **Período / Tempo** da partida | `0` = 1º tempo (`1st`), `1` = 2º tempo (`2nd`) |

### 5.4 Diferenciação entre memória emulada do PS2 (EE) e memória virtual do processo Windows

Usando `VirtualQueryEx` e `ReadProcessMemory` diretamente sobre `pcsx2-qt.exe` antes e depois de reiniciar o processo Windows, comprovou-se como o `Fastmem` do PCSX2 mapeia a RAM de 32 MB do PS2 no espaço virtual de 64 bits do Windows:

| Instância `pcsx2-qt.exe` | Endereço EE convidado (PINE) | Base `EEmem` (KUSEG) no Windows Host | Endereço Virtual Windows (Host VA) de `0x005CDA1C` | Espelhos adicionais mapeados no processo Windows |
| --- | --- | --- | --- | --- |
| **Antes do reinício** (`PID 32092`) | `0x005CDA1C` | `0x0000020263F50000` | `0x000002026451DA1C` (`valor = 1`) | `0x0000020200000000` (backing), `+0x20000000` (uncached), `+0x30000000`, `+0x80000000` (KSEG0), `+0xA0000000` (KSEG1) |
| **Após reinício** (`PID 30628`) | `0x005CDA1C` *(inalterado)* | `0x000001CECD240000` *(mudou ~209 GB)* | `0x000001CECD80DA1C` (`valor = 0`) | `0x000001CEA8440000` (backing), `+0x20000000`, `+0x30000000`, `+0x80000000`, `+0xA0000000` |

**Conclusão arquitetural:** Qualquer ferramenta externa baseada em endereços do processo Windows (estilo Cheat Engine sem resolução simbólica do `EEmem`) quebrará a cada abertura do PCSX2 por causa do ASLR/alocação dinâmica de views do Windows e enxergará até 6 cópias espelhadas do mesmo valor. O **PINE IPC** opera diretamente sobre o barramento virtual do Emotion Engine (`0x005CDA1C`), sendo totalmente imune ao ASLR do Windows.

### 5.5 Prova de Conceito (PoC) validada em tempo real

O script `d:\Projetos\Pessoal\Campeonato\poc_placar_pine.py` foi testado em partida real (**São Paulo 1 x 0 Escócia** após boot limpo) e no boot fora de partida:

```text
# Durante a partida São Paulo 1 x 0 Escócia (1ºT 05:48):
[VM=Paused] SLPM-66374 (5b8db9a9) | PLACAR: CASA 1 x 0 FORA | Tempo: 1ºT 05:48 | HUD(E/D): 1-0 | Ptrs(stats=0x00C80250, hud=0x00C8E600)

# Saída JSON (--json):
{"vm_status": 1, "vm_status_name": "Paused", "serial": "SLPM-66374", "crc": "5b8db9a9", "in_match": true, "home_score": 1, "away_score": 0, "stats_ptr": 13107792, "hud_ptr": 13166080, "half": 0, "clock_min": 5, "clock_sec": 48, "hud_left_score": 1, "hud_right_score": 0}

# Logo após reiniciar o processo PCSX2 (nos menus, antes de iniciar partida):
{"vm_status": 0, "vm_status_name": "Running", "serial": "SLPM-66374", "crc": "5b8db9a9", "in_match": false, "home_score": 0, "away_score": 0, "stats_ptr": 0, "hud_ptr": 0, "half": null, "clock_min": null, "clock_sec": null, "hud_left_score": null, "hud_right_score": null}
```

---

## 6. Resultados da R04 — Diagnóstico preliminar do Parsec e controles

### 6.1 Estado confirmado do Parsec no host

- **Versão instalada:** `Parsec 150-105c` (`app_channel = release19`), serviço `Parsec` em execução automática.
- **Driver de controles virtuais:** `Parsec Virtual USB Adapter Driver 0.3.10.0` instalado e confirmado no log oficial (`%APPDATA%\Parsec\log.txt`):
  ```text
  [D] log: Parsec release19 (150-105c, Service: 13, Loader: 17)
  [D] Parsec Virtual USB Adapter available
  [D] Using Parsec Virtual USB Adapter for host gamepad input
  ```
  *Observação relevante:* Nas versões atuais do Parsec (`150-105c`), o Parsec utiliza seu próprio **Parsec Virtual USB Adapter** (`ROOT\USB\0000`) em vez do antigo driver `ViGEmBus` (que não está instalado nem é necessário neste host).

### 6.2 Enumeração real via `XInput1_4.dll` e `SDL3.dll` (do próprio PCSX2)

Executando `diagnostico_controles_r04.py` com o controle físico do host ativo, obteve-se:

```json
{
  "xinput": [
    {
      "xinput_slot": "XInput-0",
      "connected": true,
      "win32_code": 0,
      "packet_number": 11649,
      "buttons_mask": "0x0000"
    },
    { "xinput_slot": "XInput-1", "connected": false, "win32_code": 1167, "packet_number": null, "buttons_mask": null },
    { "xinput_slot": "XInput-2", "connected": false, "win32_code": 1167, "packet_number": null, "buttons_mask": null },
    { "xinput_slot": "XInput-3", "connected": false, "win32_code": 1167, "packet_number": null, "buttons_mask": null }
  ],
  "sdl3": {
    "sdl3_version": "3.4.12",
    "count": 1,
    "devices": [
      {
        "enum_order": 0,
        "sdl_instance_id": 1,
        "pcsx2_binding_prefix": "SDL-0",
        "player_index": 0,
        "is_gamepad": true,
        "name": "Xbox Series X Controller",
        "path": "XInput#0",
        "serial": null,
        "vid": "0x045E",
        "pid": "0x0B13",
        "guid": "0300fa675e040000130b000009057801"
      }
    ]
  }
}
```

### 6.3 Como o PCSX2 associa controles às Portas 1 e 2 e implicações para o PIN de 3 botões

1. **Ponte direta `XInput#N` ↔ `SDL-N` no PCSX2:**
   - Mesmo com `XInput = false` e `SDL = true` em `[InputSources]` do `PCSX2.ini`, a `SDL3.dll` (`v3.4.12`) no Windows enumera gamepads compatíveis via backend XInput/WGI/RawInput expondo `path = "XInput#0"` e `player_index = 0`, que o PCSX2 vincula ao prefixo `SDL-0` (`[Pad1]`).
   - Atualmente, `[Pad2]` está configurado como `Type = None` no `PCSX2.ini`. Para partidas de 2 jogadores, `[Pad2]` deverá ser configurado como `Type = DualShock2` apontando para o `SDL-<player_index>` correspondente ao Player 2 (ex.: `SDL-1/...`).
2. **Ausência de identificador persistente por participante (`serial: null`):**
   - Mesmo no controle físico `Xbox Series X Controller` via Bluetooth (`BTHLE\DEV_3CFA06591106...`), o campo `SDL_GetJoystickSerial` via `XInput#0` retorna `null`.
   - Em sessões Parsec, os controles remotos são instanciados pelo `Parsec Virtual USB Adapter` como controles XInput virtuais homogêneos, recebendo slots dinâmicos (`XInput-0`..`XInput-3` → `SDL-0`..`SDL-3`) conforme a ordem em que cada cliente envia o primeiro input e conforme a presença ou não de um controle físico local no host ocupando `XInput-0` (`SDL-0`)!
3. **Validação arquitetural do PIN temporário de 3 botões:**
   - A ausência de serial persistente **confirma que o método de PIN de 3 botões via Discord (ex.: P1 = `X, X, Y`; P2 = `B, A, X`) é indispensável e tecnicamente certeiro**.
   - **Cuidado crítico na implementação:** Se o host tiver um controle físico ligado (ocupando `SDL-0`), os dois convidados do Parsec cairão em **`SDL-1` e `SDL-2`** (e não `SDL-0` e `SDL-1`!). Logo, o serviço de automação Node.js/Python não deve assumir `SDL-0` e `SDL-1` fixos: após identificar que o participante Casa digitou seu PIN no slot `XInput-i` (`SDL-i`) e o participante Fora no slot `XInput-j` (`SDL-j`), o sistema deve aplicar um perfil/mapeamento `[Pad1] -> SDL-i` e `[Pad2] -> SDL-j` antes de iniciar a partida (ou usar `inputprofiles/` do PCSX2).
   - O script `diagnostico_controles_r04.py` já implementa o algoritmo de detecção por **borda de subida (`rising = cur & ~prev`)** nos 4 slots simultaneamente, garantindo que manter um botão segurado não gere repetições falsas na janela do PIN.

---

## 7. Arquivos produzidos, preservados ou restaurados

### 7.1 Produzidos no workspace do projeto (`d:\Projetos\Pessoal\Campeonato\`)

- `poc_placar_pine.py` — **Prova de Conceito (R03)** somente-leitura para leitura do placar (`Casa x Fora`), detecção de partida ativa (`in_match`), período (`1ºT`/`2ºT`) e cronômetro (`MM:SS`) em tempo real via PINE IPC (`--watch` e `--json`).
- `diagnostico_controles_r04.py` — ** Ferramenta de diagnóstico (R04)** somente-leitura que enumera `XInput1_4.dll` e `D:\Programas\PCSX2\SDL3.dll` em JSON e inclui o listener de PIN de 3 botões por borda de subida (`--listen-seconds`).
- `relatorio_segunda_rodada_r02c_r03_r04.md` — Este relatório consolidado.

### 7.2 Preservados / Restaurados na instalação do PCSX2 (`D:\Programas\PCSX2\`)

- `roms\Bomba Patch 2009 8.4.iso` — **Intacta** (não modificada nem copiada).
- `inis\PCSX2.ini.before-pine-2026-12-22.bak` — **Intacto** (SHA-256 `21E790B05494D3CD358843B047E41FF1F4370A80DE7D6B57A24549543D503BBC`).
- `inis\PCSX2.ini` — Restaurado ao estado limpo com `EnablePINE = true`, `PINESlot = 28011`, `SDL = true`, `Pad1 = SDL-0` e `Pad2 = None` (removido o mapeamento temporário de teclado usado apenas durante os testes iniciais da R03).
- `sstates\SLPM-66374 (5B8DB9A9).01.p2s` e `.resume.p2s` — Preservados; o savestate auxiliar `.02.p2s` criado durante o teste foi removido ao final.

---

## 8. Limitações encontradas e próximos passos recomendados ao Head Técnico

### Limitações registradas

1. **Sessão Parsec com 2 clientes remotos simultâneos ausente nesta etapa:** Não havia dois jogadores remotos conectados pelo Parsec durante os testes; toda a validação de enumeração física/virtual local foi concluída com 1 controle físico (`Xbox Series X Controller` em `XInput-0`/`SDL-0`) e inspeção do driver/logs do Parsec `150-105c`.
2. **Exceção da VM ao acionar `Abandonar a partida` após savestate:** Foi observada a falha `TLB Miss, pc=0x1b6d08` → `R5900 Exception: Jump to unaligned address (PC: 0x20cd01e1)` ao abandonar uma partida oriunda de savestate.
3. **Prorrogação e disputa de pênaltis ainda não testadas:** Os endereços `0x005CDA1C` e `0x005CDA1E` foram comprovados no 1º e 2º tempos regulamentares; o placar separado de cobranças de pênaltis (caso o regulamento do campeonato tenha mata-mata com pênaltis) ainda deve ser mapeado em rodada específica.
4. **Recarregamento de `[Pad1]`/`[Pad2]` no `PCSX2.ini`:** A edição externa direta do `PCSX2.ini` com o `pcsx2-qt.exe` já aberto não recarrega os bindings automaticamente sem reinício do emulador ou troca de perfil.

### Próximos passos sugeridos (R05+)

1. **R04B (Sessão Multiplayer Parsec):** Realizar um teste curto com 2 clientes Parsec conectados ao host (com e sem o controle físico Xbox ligado no host) executando `py -3 diagnostico_controles_r04.py --listen-seconds 30` para validar:
   - a atribuição real dos slots `SDL-0`, `SDL-1` e `SDL-2`;
   - a captura simultânea dos dois PINs de 3 botões;
   - a geração automática de `[Pad1] = SDL-i` e `[Pad2] = SDL-j` no `PCSX2.ini` antes da abertura do processo `pcsx2-qt.exe` para a partida.
2. **R05 (Identificação de Times, Prorrogação/Pênaltis e Fim de Partida):**
   - Mapear os IDs dos dois times selecionados (Casa e Fora) e a flag de encerramento da partida (`Full Time`), além do placar de disputa por pênaltis.
   - Testar repetidamente se o fluxo de encerramento/nova partida deve reiniciar a VM limpa entre jogos do campeonato (evitando qualquer risco da exceção `0x20cd01e1` em `Abandonar a partida`).
3. **R06 (Integração Node.js / Discord / OBS):** Encapsular o cliente PINE somente-leitura (baseado em `poc_placar_pine.py`) em módulo Node.js (`net.Socket` TCP em `127.0.0.1:28011`) alimentando os overlays do OBS e o painel do campeonato em tempo real.
