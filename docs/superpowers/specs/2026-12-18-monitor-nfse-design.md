# Monitor de NFS-e (emitidas e tomadas) pelo Ambiente de Dados Nacional

Aprovado em 2026-12-18 (todo o histórico).

## Por quê

Ver toda NFS-e em que o CNPJ da empresa aparece, inclusive as emitidas fora do
sistema, e descobrir quando uma nota daqui não bate com a do governo.

## Abordagens

1. **Coleta automática, notas guardadas aqui (escolhida):** tela rápida,
   histórico e alertas; custa tabelas novas.
2. Consultar o governo ao abrir a tela: lenta, sem alertas, para com o ADN.
3. Terceiro (Spedy): custo, e a integração está congelada.

## API (confirmada em produção restrita em 2026-12-18)

- `GET https://adn[.producaorestrita].nfse.gov.br/contribuintes/DFe/{NSU}`,
  mTLS; NSU **exclusivo** (0 = do início); `lote=true`.
- `cnpjConsulta` (14 dígitos) sempre enviado: sem ele a consulta do
  certificado de teste voltou `REJEICAO` sem nenhum erro.
- 200 `DOCUMENTOS_LOCALIZADOS`; 404 `NENHUM_DOCUMENTO_LOCALIZADO` (E2220) =
  nada novo; 400 `REJEICAO` com `Erros[{Codigo, Descricao}]`.
- Item: `NSU`, `ChaveAcesso`, `TipoDocumento` (NFSE/EVENTO), `TipoEvento`,
  `ArquivoXml` (GZip+Base64), `DataHoraGeracao`.
- O manual não informa limite de consultas.

## Comportamento

- Sempre em **produção**, só leitura, qualquer que seja o ambiente de emissão.
- Laço próprio, paralelo às filas de emissão: ADN lento não atrasa nota.
- Lote com documentos: consulta o próximo em seguida (pausa de 2 s). Sem
  novidade: +1 h. Falha de rede: +15 min. Rejeição: +6 h. Certificado vencido:
  nem consulta, +6 h.
- Lote gravado na mesma transação do NSU: uma queda nunca pula documento.
- XML ilegível não trava a fila nem some: fica guardado e contado na tela.
- Evento pode chegar antes da nota; a situação é acertada nos dois casos.
- O monitor **só avisa**: nunca altera `emissoes`.

## Conferência das emitidas

Vínculo pela chave. Alerta quando valor, cliente ou competência diferem, quando
a nota ligada foi emitida pelo portal, ou quando foi cancelada/substituída no
governo e aqui não.

## Tela

`/monitor-nfse`, grupo Notas: abas Emitidas/Tomadas, competência, situação,
busca, totais (só notas válidas), XML, "Atualizar agora". Intermediário aparece
em Tomadas, identificado.

## Fora

NF-e de compra, e-mail, manifestação do tomador, procuração.

## Plano (execução direta, testes primeiro)

1. `nfse_core/adn.py`: cliente e leitura da resposta.
2. `app/leitura_nfse.py`: extrai os campos do XML. Comparação compartilhada em
   `app/conferencia_nfse.py`.
3. Modelos `NotaNacional`, `EventoNotaNacional`, `MonitorNfse` e migração após
   `0a9b8c7d6e5f`.
4. `app/monitor_nfse.py`: coleta e laço, iniciado por `loop_worker`.
5. `app/routers/monitor_nfse.py`: lista, status, atualizar, XML.
6. Tela, menu e e2e.
