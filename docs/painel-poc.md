# Painel local do Bridge

Use Node 20+ e, para execução real, Windows com Python 3.10+ de 64 bits disponível via py -3. Inicie o obs-tournament-bracket normalmente na porta 3000. BRACKET_URL e BRIDGE_PORT podem ser alterados no ambiente.

- Rode `npm run poc` e acesse http://127.0.0.1:3100. Selecione uma fase e um confronto com ambos os participantes preenchidos. Validar confronto consulta novamente o placar e confere jogadores, times e regras sem acionar Python.
- Em uma sessão de teste, abra PCSX2 2.8.2 com Bomba Patch 2009 8.4, SLPM-66374, CRC 5B8DB9A9, PINE local 28011. Use apenas uma instância. Configure Círculo do Pad1 também como Keyboard/X, mantendo os controles dos participantes.
- Use o template do relatório em docs/reports/relatorio_bypass_escalacao.md. Se precisar criá-lo, preserve os saves existentes, configure P1 casa e P2 fora, Figueirense x Botafogo, escolha uniformes e salve no Slot 8 no topo do Menu de Configuração. Reinicie a VM e deixe no menu principal. O Bridge não cria nem grava slots.
- Pare o processo de validação com Ctrl+C. Rode `npm run poc -- --live`, recarregue a página e clique em Atualizar. Confira o confronto antes de confirmar. O carregamento substitui a sessão do emulador, inclusive se o slot estiver errado. Ele só ocorre após a verificação do menu. A identificação do conteúdo do slot é feita depois de carregá-lo. Não toque nos controles durante a preparação.
- O adaptador confere os IDs, duração e limite antes da transição e os IDs e limite depois. Verifique visualmente os uniformes e a escalação. Teste a troca de um jogador de cada lado e inicie manualmente. Para outro teste, reinicie a VM no menu principal. Em caso de falha, confira o jogo antes de qualquer nova tentativa.

Apenas /poc/prepare no servidor de teste pode executar o adaptador. O modo padrão npm start continua sem execução. O placar é somente leitura. Os ajustes persistem no navegador por confronto. As cores dos uniformes são herdadas. O tempo efetivo em campo, o Parsec e esta implementação Windows precisam de validação real. Testes locais com npm test e py -3 -m unittest discover -s scripts.
