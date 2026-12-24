# Relatório técnico — primeira rodada de investigação

**Projeto:** automação de campeonatos de Bomba Patch no PCSX2  
**Escopo executado:** R01 — diagnóstico do ambiente; R02 — comunicação PINE IPC  
**Data:** 22/12/2026  
**Classificação geral da rodada:** Em investigação

## 1. Resumo executivo

- O host selecionado contém uma instalação **PCSX2 v2.8.2**, identificada no log do próprio emulador.
- A ROM está no caminho esperado e foi identificada pelo PCSX2 como **World Soccer Winning Eleven 10**, serial **SLPM-66374**. Não foram usados endereços de memória de outros jogos.
- O SHA-256 calculado localmente para a ISO é `7a4c83b79cdf393c98116eeb9c0208661077fc4210888b0a665ad9d185d04c03`.
- A configuração atual utiliza **SDL** como fonte de entrada; **XInput** e **DInput** estão desativados na configuração do PCSX2. O Pad1 está mapeado para `SDL-0`; Pad2 está como `None`.
- O PINE IPC está presente na versão instalada e usa, no Windows, TCP local em `127.0.0.1:28011`. A opção estava desativada (`EnablePINE = false`). Foi criado backup e a opção foi habilitada para o próximo teste.
- A sonda somente-leitura foi produzida, mas não conseguiu conectar porque não havia um servidor PINE ouvindo na porta durante o teste (`Connection refused`). Portanto, ainda **não há comprovação prática** de consulta de versão, título, status ou leitura de memória nesta instalação.
- A versão do Parsec não pôde ser confirmada a partir dos arquivos acessíveis nesta rodada. Também não havia evidência de dois controles ativos no log/na configuração disponível.

## 2. Ambiente identificado

### 2.1 PCSX2

- Executável: `pcsx2-qt.exe`
- Versão: **2.8.2**
- Evidência: `logs/emulog.txt`, linhas iniciais:
  - `PCSX2 v2.8.2`
  - `Current version: v2.8.2`
- Instalação portátil indicada pela presença de `portable.txt`.
- Arquivo principal de configuração: `inis/PCSX2.ini`
- Log: `logs/emulog.txt`
- Save states: `sstates/`
- Perfis de entrada: `inputprofiles/`
- O log registra SDL carregado e `885 gamepad mappings`.

### 2.2 Host conforme o log do PCSX2

- Sistema: Windows 10+ detectado pelo PCSX2; o ambiente da investigação é Windows 11 Pro.
- CPU: AMD Ryzen 7 5800X, 8 núcleos / 16 threads.
- GPU: NVIDIA GeForce RTX 3070.
- Memória física reportada: aproximadamente 31,92 GB.
- Extensões CPU detectadas: AVX e AVX2.

### 2.3 ROM

- Caminho: `D:\Programas\PCSX2\roms\Bomba Patch 2009 8.4.iso`
- Tamanho: `1,833,893,888` bytes.
- SHA-256: `7a4c83b79cdf393c98116eeb9c0208661077fc4210888b0a665ad9d185d04c03`
- Serial: `SLPM-66374`
- Identificação no cache/lista do PCSX2: **World Soccer Winning Eleven 10**.
- O log indica a abertura da ISO e o tipo de imagem/disco; também registra `Invalid layer1 Primary Volume Descriptor`, seguido da abertura como DVD de camada única ou desconhecida. Isso foi apenas registrado, não corrigido.

### 2.4 Parsec

- **Versão não confirmada nesta rodada.** Não foi encontrado executável, arquivo de configuração ou log do Parsec dentro da pasta selecionada.
- A confirmação exige consulta no host ao aplicativo instalado (por exemplo, versão exibida no próprio Parsec ou inventário do Windows), que não foi possível obter por meio dos artefatos acessíveis nesta execução.

### 2.5 Dispositivos de controle

Configuração encontrada em `inis/PCSX2.ini`:

```ini
[InputSources]
SDL = true
DInput = false
XInput = false
SDLControllerEnhancedMode = true

[Pad1]
Type = DualShock2
Up = SDL-0/DPadUp
Triangle = SDL-0/FaceNorth
Circle = SDL-0/FaceEast
Cross = SDL-0/FaceSouth
Square = SDL-0/FaceWest

[Pad2]
Type = None
```

Conclusões limitadas:

- O PCSX2 está configurado para receber o primeiro controle via SDL.
- Não há Pad2 configurado neste momento.
- Isso não prova que o Parsec não disponibiliza controles; apenas mostra que não havia um segundo controle configurado/observável na configuração do PCSX2 durante a coleta.
- A diferenciação individual de dispositivos, botões pressionados versus mantidos e reconexão ainda não foi testada.

## 3. Ferramentas encontradas

- `pcsx2-qt.exe` — emulador.
- `SDL3.dll` — biblioteca de entrada SDL distribuída junto ao PCSX2.
- `resources/game_controller_db.txt` — banco de mapeamentos de controles.
- `utils/bulk_compression.py` — utilitário distribuído com a instalação; não foi necessário para R01/R02.
- Não foram encontrados, na pasta selecionada, executáveis de Cheat Engine, ferramentas XInput dedicadas ou um cliente PINE pronto.
- O ambiente de shell desta execução não expôs `powershell.exe`, `reg.exe` ou `wmic.exe`; por isso, a versão do Parsec e o inventário global de dispositivos não puderam ser confirmados por esses meios.

## 4. R02 — PINE IPC

### 4.1 Configuração

Antes da alteração:

```ini
EnablePINE = false
PINESlot = 28011
```

A configuração foi preservada em:

`D:\Programas\PCSX2\inis\PCSX2.ini.before-pine-2026-12-22.bak`

SHA-256 do arquivo original e do backup:

`21e790b05494d3cd358843b047e41ff1f4370a80de7d6b57a24549543d503bbc`

Depois da alteração, o arquivo ativo contém:

```ini
EnablePINE = true
PINESlot = 28011
```

A ISO não foi modificada.

### 4.2 Sonda produzida

Arquivo:

`D:\Programas\PCSX2\investigacao_pine_probe.py`

A sonda:

- conecta a `127.0.0.1:28011`;
- consulta versão, título, ID, UUID, versão do jogo e status;
- aceita opcionalmente um endereço para uma leitura `Read32`;
- não envia `Write8`, `Write16`, `Write32` ou `Write64`;
- não altera a ISO nem arquivos do jogo.

Exemplo de execução:

```text
python investigacao_pine_probe.py --host 127.0.0.1 --port 28011
python investigacao_pine_probe.py --read32 0x00100000
```

### 4.3 Resultado prático

Resultado executado durante a rodada:

```text
NÃO CONECTADO: [Errno 111] Connection refused
Verifique se o PCSX2 está aberto, EnablePINE=true e a porta está livre.
```

A porta `28011` também não estava ouvindo no momento da verificação.

**Interpretação:** o teste de disponibilidade falhou por ausência de um processo PCSX2 com PINE ativo naquele momento. Não é evidência de que o PINE seja incompatível; é uma execução inconclusiva que precisa ser repetida com o emulador aberto e uma VM ativa.

### 4.4 Protocolo relevante para o próximo teste

A implementação oficial do PCSX2 documenta os comandos PINE para leituras de 8, 16, 32 e 64 bits, além de comandos de metadados como versão, título, ID, versão do jogo e status. No Windows, o servidor é TCP local e o slot padrão é 28011. O pacote começa com um inteiro little-endian de tamanho; cada comando inclui opcode e, para leitura, endereço EE de 32 bits.

Isso permite uma prova inicial segura:

1. abrir o PCSX2 com a configuração PINE ativa;
2. iniciar a ROM e aguardar a VM estar executando;
3. executar a sonda sem endereço;
4. validar resposta de versão, ID e status;
5. somente depois testar leituras de memória de endereços levantados experimentalmente.

## 5. O que foi comprovado e o que permanece em aberto

### Comprovado

- PCSX2 instalado e executável identificado.
- Versão 2.8.2 obtida do log do próprio emulador.
- ROM localizada e hash SHA-256 calculado localmente.
- Serial e identificação do jogo registrados.
- Configuração SDL/Pad1/Pad2 inspecionada.
- PINE configurável via `EnablePINE` e `PINESlot` no arquivo local.
- Backup da configuração original criado.
- Sonda de comunicação somente-leitura criada.
- Tentativa de conexão registrada como recusada, sem inventar resposta.

### Ainda em investigação

- Versão exata do Parsec.
- Inventário dos controles virtuais do Parsec no Windows.
- Identificação individual dos dispositivos e seus IDs persistentes.
- Teste de sequência PIN de três botões.
- Comunicação PINE com PCSX2 em execução.
- Consulta de status/título/ID por PINE.
- Leitura de memória emulada por PINE.
- Localização e validação do placar.
- Estabilidade dos endereços após reiniciar partida e emulador.

## 6. Limitações e tentativas malsucedidas

1. Não havia PCSX2 ativo ouvindo PINE quando a sonda foi executada; o teste terminou com `Connection refused`.
2. Não foi feita nenhuma leitura de memória sem uma VM ativa, para evitar confundir ausência de conexão com endereço inválido.
3. Não foi possível confirmar Parsec por arquivos da pasta selecionada.
4. Não havia dois jogadores/controles documentados na configuração atual; Pad2 está como `None`.
5. Não foram usados endereços publicados na internet.
6. Não foi modificada a ISO original.

## 7. Instruções para reproduzir R01/R02

1. Abra `D:\Programas\PCSX2\pcsx2-qt.exe`.
2. Confirme que o arquivo ativo contém `EnablePINE = true` e `PINESlot = 28011`.
3. Abra a ROM `Bomba Patch 2009 8.4.iso` e aguarde a VM iniciar.
4. Em outro terminal, execute:

   ```text
   cd /d D:\Programas\PCSX2
   python investigacao_pine_probe.py --host 127.0.0.1 --port 28011
   ```

5. Guarde a saída completa da sonda e o `logs/emulog.txt`.
6. Se o PCSX2 estiver ouvindo, repita a sonda enquanto a partida estiver em uma tela conhecida.
7. Não use `--read32` com endereços não validados; o argumento existe apenas para a fase posterior de testes controlados.
8. Para desfazer a alteração de configuração, substitua `inis/PCSX2.ini` pelo backup criado, com o PCSX2 fechado.

## 8. Recomendação para a próxima rodada

1. Repetir R02 com o PCSX2 realmente aberto, ROM carregada e PINE habilitado; capturar as respostas dos comandos de metadados.
2. Confirmar a versão do Parsec diretamente no host.
3. Capturar o inventário de dispositivos SDL/XInput antes de alterar mapeamentos.
4. Configurar um segundo controle somente após confirmar os IDs dos dispositivos, mantendo backup da configuração.
5. Fazer a prova de conceito do placar usando varredura diferencial e validação por múltiplos estados de jogo, sem aceitar um endereço por coincidência.
6. Somente depois de estabilizar a leitura de memória, avançar para PIN de três botões e identificação de Player 1/Player 2.

## 9. R02B — confirmação do ambiente de execução

### 9.1 Ambiente real dos comandos

Os comandos executados nesta rodada não foram executados diretamente no Windows host. Eles rodaram em um ambiente Linux isolado/sandbox:

- Kernel reportado: Linux `6.8.0-149-generic`, arquitetura `x86_64`.
- Identidade do sistema: `Linux claude ... Ubuntu SMP`.
- O diretório de trabalho foi um mount da pasta selecionada, não o sistema de arquivos nativo do Windows.
- Não foi detectado WSL pela evidência disponível (`/proc/version` não continha `microsoft`).
- Não foi detectado container Docker clássico por `/.dockerenv`; isso não transforma o ambiente em Windows e não altera a conclusão de que é uma sandbox Linux isolada.
- Não houve acesso ao namespace de processos do Windows host.

O acesso a `D:\Programas\PCSX2` ocorreu por uma montagem de arquivos. Isso permite ler, calcular hash, editar configuração e criar scripts nessa pasta, mas não permite concluir que processos Windows estejam acessíveis.

### 9.2 Por que os executáveis Windows não estavam acessíveis

`powershell.exe`, `pwsh.exe`, `reg.exe`, `wmic.exe`, `cmd.exe`, `tasklist.exe` e `netstat.exe` não foram encontrados no `PATH` Linux nem em caminhos acessíveis da sessão. A causa observada é a separação entre a sandbox Linux e o host Windows, não a ausência desses programas no Windows host.

Portanto, os testes anteriores não provaram que essas ferramentas estejam desinstaladas no Windows; provaram somente que não estão disponíveis dentro desta sandbox.

### 9.3 Significado de 127.0.0.1

O `127.0.0.1` usado pela sonda é o loopback da sandbox Linux. Ele não foi comprovado como sendo o mesmo loopback do Windows host. A verificação local mostrou apenas que não havia serviço ouvindo na porta `28011` dentro da sandbox:

```text
nc: connect to 127.0.0.1 port 28011 (tcp) failed: Connection refused
```

Assim, o resultado anterior e o resultado desta rodada (`Connection refused`) **não podem ser usados para afirmar que o PINE está desligado no Windows**. É necessário executar a sonda no próprio Windows host, ou em um ambiente explicitamente compartilhado com a pilha de rede e processos do host.

## 10. R02B — validação da configuração PINE

### 10.1 Arquivo ativo e backup

O arquivo ativo é:

`D:\Programas\PCSX2\inis\PCSX2.ini`

Ele contém:

```ini
EnablePINE = true
PINESlot = 28011
```

O backup é:

`D:\Programas\PCSX2\inis\PCSX2.ini.before-pine-2026-12-22.bak`

Ele contém:

```ini
EnablePINE = false
PINESlot = 28011
```

Hashes atuais:

- Ativo: `6f31ed590510901146d2bef1bc77b22598ee5ca06840fb374fba468c2a98a698`
- Backup: `21e790b05494d3cd358843b047e41ff1f4370a80de7d6b57a24549543d503bbc`

### 10.2 Estado do processo e porta

Não foi possível abrir ou reiniciar o PCSX2 no Windows host a partir da sandbox. Não foi possível carregar a ROM, pausar/retomar o jogo ou inspecionar o processo Windows.

A porta `28011` não estava ouvindo **na sandbox Linux**. Não há evidência válida de que ela esteja ou não ouvindo no Windows host.

Também não foram encontradas mensagens PINE no `logs/emulog.txt` disponível. Isso é compatível com o fato de o log acessível ser anterior a uma inicialização válida com PINE ativo, mas não permite concluir a causa sozinho.

## 11. R02B — sonda PINE atualizada

`investigacao_pine_probe.py` foi atualizado com base no arquivo oficial da tag v2.8.2:

- interpreta `0x00` como `IPC_OK`;
- interpreta `0xFF` como `IPC_FAIL`;
- valida resposta de falha com tamanho de um byte;
- decodifica textos prefixados por tamanho e terminados em NUL;
- decodifica versão, título, serial, CRC/UUID e versão do jogo;
- decodifica o status numérico little-endian e exibe `Running`, `Paused` ou `Shutdown`;
- valida limites e tamanhos de frames, textos e leituras;
- decodifica leituras 8/16/32/64-bit em little-endian;
- usa uma conexão por consulta, fechando o socket após cada operação e permitindo nova conexão após falha;
- mantém somente comandos de consulta e leitura: não usa escrita, save state ou load state;
- retorna códigos distintos: `0` sucesso, `2` transporte, `3` protocolo/IPC/metadado, `4` leitura solicitada.

Execução nesta sandbox, sem PCSX2 compartilhando o loopback:

```text
PINE probe: alvo=127.0.0.1:28011 somente-leitura=true
version: ERRO 127.0.0.1:28011: [Errno 111] Connection refused
...
status: ERRO 127.0.0.1:28011: [Errno 111] Connection refused
```

O script foi compilado com `python3 -I -m py_compile` sem erro.

## 12. R02B — critérios de comunicação ainda não atendidos

Os seguintes critérios continuam **não comprovados**, por limitação de acesso ao Windows host:

- comunicação real com o PCSX2;
- metadados da ROM por PINE;
- leitura de um endereço válido previamente identificado no debugger;
- testes nos estados sem jogo, executando, pausado, retomado e após reinício;
- versão do Parsec;
- enumeração SDL/XInput no host;
- distinção entre dois controles Parsec.

Não avancei para R03, pois os critérios obrigatórios de PINE não foram atendidos e não há endereço de memória previamente validado disponível nesta rodada.

## 13. Procedimento manual obrigatório no Windows host

Executar no **PowerShell do Windows host**, não nesta sandbox:

```powershell
Set-Location 'D:\Programas\PCSX2'
python .\investigacao_pine_probe.py --host 127.0.0.1 --port 28011
Get-NetTCPConnection -LocalPort 28011 -State Listen -ErrorAction SilentlyContinue
Get-Process pcsx2-qt -ErrorAction SilentlyContinue
Select-String -Path .\logs\emulog.txt -Pattern 'PINE|PCSX2 v'
```

Se Python não estiver disponível, usar o `py` do host:

```powershell
py -3 .\investigacao_pine_probe.py --host 127.0.0.1 --port 28011
```

### Sequência de estados

1. Fechar o PCSX2 completamente.
2. Confirmar no arquivo ativo `EnablePINE = true` e `PINESlot = 28011`.
3. Abrir o PCSX2 e executar a sonda com o PCSX2 sem jogo carregado. Registrar a saída; o PINE pode responder `Shutdown` ou rejeitar comandos que exigem VM.
4. Carregar a ROM e aguardar o jogo em execução. Executar:

   ```powershell
   py -3 .\investigacao_pine_probe.py
   ```

5. Pausar pelo PCSX2 e repetir a sonda.
6. Retomar o jogo e repetir a sonda.
7. Fechar e reiniciar o PCSX2, carregar novamente a ROM e repetir a sonda.
8. Para a leitura de memória, usar somente um endereço obtido no debugger desta ROM:

   ```powershell
   py -3 .\investigacao_pine_probe.py --read32 0xENDERECO_VALIDADO --required-read
   ```

   Substituir `0xENDERECO_VALIDADO` por um endereço real documentado pelo Head; não usar `0x00100000` como se fosse um endereço de placar.

9. Salvar as saídas de cada estado, o log e a saída de:

   ```powershell
   Get-NetTCPConnection -LocalPort 28011 -ErrorAction SilentlyContinue | Format-List *
   Get-Process pcsx2-qt | Format-List *
   ```

### Diagnóstico de Parsec e controles no host

No PowerShell do host:

```powershell
Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
  Where-Object { $_.DisplayName -match 'Parsec' } |
  Select-Object DisplayName, DisplayVersion, InstallLocation

Get-PnpDevice -PresentOnly | Where-Object {
  $_.Class -match 'HID|Xbox|Game' -or $_.FriendlyName -match 'controller|gamepad|Parsec|Xbox|virtual'
} | Format-Table Status, Class, FriendlyName, InstanceId -AutoSize
```

A enumeração SDL deve ser feita com o PCSX2 aberto, no menu de configuração de controles, ou por um pequeno programa SDL executado no host. A configuração do PCSX2 atualmente informa `SDL = true`, `XInput = false`, `DInput = false`, Pad1 em `SDL-0` e Pad2 como `None`; isso não substitui a enumeração dos dispositivos presentes.

## 14. Fontes técnicas consultadas

- [PCSX2 — PINE.cpp v2.8.2](https://github.com/PCSX2/pcsx2/blob/v2.8.2/pcsx2/PINE.cpp)

## 15. Fontes técnicas consultadas anteriormente


- [PCSX2 — PINE.cpp](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/PINE.cpp)
- [PCSX2 — PINE.h](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/PINE.h)
- [PCSX2 — Socket IPC implementation, PR #3591](https://github.com/PCSX2/pcsx2/pull/3591)
- [PCSX2 Documentation — IPC Protocol](https://wiki.pcsx2.net/PCSX2_Documentation/IPC_Protocol)
- [GovanifY/pine — PINE Reference Implementation](https://github.com/GovanifY/pine)
