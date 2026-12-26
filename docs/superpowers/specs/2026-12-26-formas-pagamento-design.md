# Cadastro de formas de pagamento (design curto)

## Intenção
A forma de pagamento hoje é uma lista fixa de códigos `tPag` na tela de emissão e o
XML só gera `<card>` mínimo (`tpIntegra=2`, fix da rejeição 391). O usuário quer um
lugar para cadastrar formas de pagamento por empresa (ex.: "Cartão Stone crédito")
que alimente a emissão de NF-e e NFC-e conforme o layout, e sirva de informação na NFS-e.

## Escopo
- Dentro: cadastro por empresa; seleção na emissão de NF-e/NFC-e; dados do cartão
  (CNPJ da credenciadora e bandeira) saindo no XML quando cadastrados.
- Fora (não-objetivos): pagamento dividido (várias linhas `detPag`), troco, código de
  autorização (`cAut`), integração TEF. NFS-e: o XML nacional não carrega forma de
  pagamento, então fica só como informação, sem mudança nesta entrega.

## Abordagens consideradas
1. **Cadastro simples, uma forma por nota (escolhida pelo usuário).** Pequeno, reaproveita o fluxo atual.
2. Cadastro + pagamento dividido: atende o layout completo, mas mexe em tela, schema e worker. Adiado.

## Design
- Tabela `formas_pagamento`: `id`, `empresa_id` (FK), `nome` (≤60), `codigo_tpag`
  (2 dígitos, validado contra `FORMAS_PAGAMENTO_NFE`), `cnpj_credenciadora` (14 dígitos,
  opcional, só 03/04), `bandeira` (código `tBand` 2 dígitos, opcional, só 03/04),
  `ativo`. Único por (`empresa_id`, `nome`). CNPJ e bandeira só valem juntos.
- Padrões: Dinheiro, Crédito, Débito, PIX, Boleto e Outros são criados na primeira
  listagem de cada empresa (idempotente), cobrindo empresas existentes e novas sem
  tocar nos caminhos de criação. Assim a emissão nunca fica sem opção.
- API `/api/formas-pagamento` (listar, criar, editar, ativar/inativar), isolada por
  empresa como `produtos`.
- Emissão: o corpo passa a aceitar `forma_pagamento_id`; o backend resolve e grava na
  emissão `forma_pagamento` (tPag), `nome_pagamento`, `cnpj_credenciadora` e `bandeira`
  (cópia: editar o cadastro depois não altera nota já emitida). `forma_pagamento`
  (código) segue aceito sem o id, para não quebrar o que existe.
- XML: `<card>` com `tpIntegra=1` + `CNPJ` + `tBand` quando ambos cadastrados; senão
  `tpIntegra=2` (comportamento atual). `tPag=99` usa o nome cadastrado como `xPag`
  (2–60 caracteres), que é como "criar forma nova" funciona fora da tabela oficial.
- Frontend: página "Formas de pagamento" (menu, após Produtos) no mesmo padrão de
  lista + painel lateral de Produtos; o select da emissão lista as formas ativas da empresa.

## Fica para quem constrói
Rótulos exatos, lista de bandeiras (tabela `tBand`: 01 Visa, 02 Mastercard, 03 Amex,
04 Sorocred, 05 Diners, 06 Elo, 07 Hipercard, 08 Aura, 09 Cabal, 99 Outros), testes
(unidade do XML contra o XSD, API, e2e da tela).
