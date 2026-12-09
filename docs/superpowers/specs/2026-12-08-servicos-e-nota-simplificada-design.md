# Múltiplos serviços por empresa + nota simplificada (NFS-e, NF-e, NFC-e)

Data: 2026-12-08 · Origem: [docs/BACKLOG.md](../../BACKLOG.md)

## Intenção

Emitir uma nota em poucos toques: escolher o item → digitar o valor → escolher o cliente →
conferir → confirmar. Hoje a emissão avulsa da NFS-e pede tudo de novo e a de NF-e/NFC-e é a tela
completa, com vários itens, quantidade, CFOP e frete. O mesmo fluxo vai rodar depois no WhatsApp,
por isso a lógica fica no backend e não na tela.

Para emitir NFS-e com vários serviços, a empresa precisa poder cadastrar mais de um serviço, cada um
com os próprios dados fiscais.

## Metas

1. A empresa cadastra N serviços de NFS-e, cada um com todos os dados fiscais de serviço.
2. A emissão de NFS-e (avulsa, CSV Stone, webhook Stone, worker direto e Spedy) usa os dados fiscais
   do serviço da nota, não mais os da empresa.
3. Tela de **nota simplificada** para NFS-e, NF-e e NFC-e, com uma etapa por vez.
4. A lógica do fluxo (opções, prévia, confirmação) fica num módulo de backend reaproveitável pelo
   WhatsApp.

## Fora do escopo

- O WhatsApp em si.
- Nota simplificada com mais de um item: quem precisa de vários itens usa a tela completa, que
  continua como está.
- Vincular `ModeloDescricao` a serviço.
- Evoluir a integração Spedy (está congelada). Ela só passa a ler os campos do serviço em vez dos da
  empresa, de forma mecânica e sem comportamento novo.

## O que não pode acontecer

- Uma empresa que já emite parar de emitir depois do deploy: a migração precisa deixar cada empresa
  com um serviço idêntico aos dados de hoje, e esse serviço é o padrão.
- Nota de NF-e/NFC-e rejeitada pela SEFAZ por `vProd ≠ qCom × vUnCom`.
- Queimar número de nota numa prévia: a prévia não reserva número.

## Abordagens consideradas

| | Como funciona | Prós | Contras |
|---|---|---|---|
| **A. Módulo de backend + endpoints próprios (escolhida)** | `app/emissao_simplificada.py` calcula as opções, a prévia e a confirmação para os 3 tipos. A tela só mostra o resultado. | O WhatsApp chama o mesmo código; a conta valor→quantidade fica num lugar só e é testada no pytest. | Mais endpoints novos. |
| B. Assistente só no frontend | A tela calcula a quantidade e chama `POST /emissoes/manual` e `POST /emissoes-nfe`. | Menos backend. | Regras duplicadas no WhatsApp; conta de arredondamento no JS. |

Decidida pelo Claude (o usuário delegou o como), por causa do WhatsApp.

## Decisões do usuário

- Levar **todos** os dados fiscais de serviço para dentro de cada serviço (2026-12-08).
- Valer para NFS-e, NF-e e NFC-e.
- **Valor na NF-e/NFC-e (opção A):** o usuário digita o **valor total**; a quantidade é calculada
  pelo `valor_unitario_padrao` do produto. A nota simplificada tem **um item só**.
- Se houver só um item disponível, a etapa de escolha é pulada.

## Design

### 1. Tabela `servicos` (só NFS-e)

Nova tabela `servicos`:

| coluna | tipo | origem |
|---|---|---|
| id | uuid pk | — |
| empresa_id | fk empresas, not null | — |
| nome | String(80), not null | novo (rótulo na tela, ex.: "Corte de cabelo") |
| codigo_tributacao | String(6), not null | Empresa |
| codigo_tributacao_municipal | String(3), null | Empresa |
| cnae | String(10), null | Empresa |
| nbs_code | String(20), null | Empresa |
| aliquota_iss | Numeric(5,2), null | Empresa |
| ibs_cbs_cst | int, null | Empresa |
| ibs_cbs_classificacao | int, null | Empresa |
| ibs_cbs_codigo_indicador_operacao | String(20), null | Empresa |
| descricao_padrao | String(2000), not null | Empresa.descricao_servico_padrao |
| padrao | bool, not null, default false | novo |
| ativo | bool, not null, default true | novo |
| criado_em | timestamptz | — |

- Índice único parcial: no máximo **um** `padrao = true` por empresa.
- Ficam na empresa: regime (op_simp_nac, regime_apuracao_sn), local de prestação, ambiente,
  série/numeração, certificado, provedor, tudo de NF-e.
- `Emissao.servico_id` (fk servicos, **nullable** no banco). Notas antigas recebem o serviço migrado
  da empresa.

**Migração em duas etapas (dois arquivos alembic, mesmo projeto):**
1. Cria `servicos`, insere um serviço "Serviço principal" por empresa copiando os campos atuais
   (`padrao = true`), cria `emissoes.servico_id` e preenche todas as emissões existentes com esse
   serviço. Downgrade apaga a coluna e a tabela.
2. Só depois que todo o código lê de `servicos`: remove as 9 colunas de `empresas`. Downgrade
   recria as colunas e copia de volta do serviço padrão.

### 2. Quem passa a ler do serviço

| Lugar | Hoje | Depois |
|---|---|---|
| [app/adapters/dps_builder.py](../../../app/adapters/dps_builder.py) `montar_dps_data` | campos de `empresa` | recebe `servico: Servico` |
| [app/adapters/spedy_payload.py](../../../app/adapters/spedy_payload.py) `montar_payload_spedy` | campos de `empresa` | recebe `servico: Servico` (troca mecânica) |
| [app/worker.py](../../../app/worker.py) | — | carrega `emissao.servico_id`; se nulo, usa o serviço padrão da empresa |
| [app/routers/emissoes.py](../../../app/routers/emissoes.py) CSV | `empresa.descricao_servico_padrao` | serviço padrão; grava `servico_id` |
| [app/routers/webhook_stone.py](../../../app/routers/webhook_stone.py) | idem | serviço padrão; grava `servico_id` |
| `POST /emissoes/manual` | — | aceita `servico_id` opcional (default = padrão) e grava |
| [app/routers/empresas.py](../../../app/routers/empresas.py) criar/editar | grava os 9 campos | criação: cria o serviço padrão com os campos recebidos (o contrato da criação não muda). Edição: os campos de serviço saem do `PUT /empresas/mim` |
| [scripts/criar_empresa.py](../../../scripts/criar_empresa.py) | idem | cria o serviço padrão |
| `EmpresaDetalheOut` ([app/schemas.py](../../../app/schemas.py)), `frontend/src/api/types.ts`, `empresas.ts`, `e2e/fixtures.ts` | expõem os 9 campos | saem do detalhe da empresa; passam para `ServicoOut` |
| ~38 arquivos de teste que fazem `Empresa(codigo_tributacao=…)` | — | centralizar num helper de fixture (`tests/apoio.py`) que cria empresa + serviço padrão, antes da migração 2 |

(`spedy_provisionamento.py` não lê nenhum dos 9 campos: nada a mudar.)

**Liberação** (*decisão do Claude*): a migração 2 (drop das colunas) vai num **deploy posterior**.
Motivo: em produção, `alembic upgrade head` roda quando a API sobe, e o worker é outro container.
Se as duas migrações forem no mesmo deploy, o worker antigo ainda pode tentar ler colunas que já
foram apagadas. A migração 2 fica no plano como a última tarefa, marcada "só depois que o deploy
anterior estiver estável".

Empresa sem serviço ativo: a emissão de NFS-e é recusada com 422 ("Cadastre um serviço").

### 3. CRUD de serviços

`app/routers/servicos.py`, inspirado em `produtos.py` (que lista tudo e inativa via `DELETE`):
- `GET /servicos` — lista todos, com o campo `ativo`
- `POST /servicos` · `PUT /servicos/{id}` · `POST /servicos/{id}/padrao` (marca padrão, desmarca o
  anterior na mesma transação)
- Inativar em vez de apagar (`ativo=false`); não dá para inativar o padrão sem antes escolher outro.
- Validação de verdade no schema pydantic: hoje não existe. Exemplos: `codigo_tributacao` com
  6 dígitos, municipal com 3, `aliquota_iss` entre 0 e 100 (evita o 500 por estouro do
  Numeric(5,2)), NBS no formato `X.XXXX.XX.XX`.
- Permissão (*decisão do Claude*): leitura para qualquer membro da empresa (quem emite precisa ver);
  escrita só para admin da empresa (`exigir_admin_empresa`), como os campos fiscais de hoje.

Frontend: página **Serviços** (`/servicos`, igual a `ProdutosPage`), item no menu. A seção de
serviço da `EditarEmpresaPage` sai e vira um link para Serviços. Na `EmissaoAvulsaPage`, entra um
seletor de serviço (pré-seleciona o padrão).

### 4. Nota simplificada — backend

Módulo `app/emissao_simplificada.py` (funções puras + acesso à sessão), exposto por
`app/routers/emissao_simplificada.py`, com prefixo `/emissao-simplificada`:

**`GET /opcoes`** → o que a empresa pode emitir:
```json
{
  "tipos": [
    {"tipo": "nfse", "itens": [{"id": "...", "nome": "Corte", "valor_unitario": null}]},
    {"tipo": "nfe",  "itens": [{"id": "...", "nome": "Gasolina", "valor_unitario": "6.2500"}]},
    {"tipo": "nfce", "itens": [...]}
  ]
}
```
Um tipo aparece quando a empresa está apta:
- `nfse`: tem ≥1 serviço ativo.
- `nfe`: tem `inscricao_estadual`, `crt` e `uf`, e ≥1 produto ativo com `valor_unitario_padrao`.
- `nfce`: igual à NF-e e com `nfce_csc_configurado`.

Os produtos sem `valor_unitario_padrao` não aparecem na simplificada (não dá para calcular a
quantidade).

**`POST /previa`** — entrada: `{tipo, item_id, valor, cliente_id | null}`. Não grava nada e não
reserva número. Devolve o resumo que a tela de validação mostra:
- NFS-e: serviço, descrição (a `descricao_padrao` do serviço), valor, tomador, competência (mês
  atual).
- NF-e/NFC-e: produto, quantidade calculada, unidade, valor unitário, valor total, cliente, CFOP,
  natureza da operação, forma de pagamento.
- Erros de validação em lista (`erros: [...]`), sem estourar 422, para a tela mostrar na etapa de
  conferência. Ex.: cliente sem endereço completo na NF-e, NFC-e acima do limite para consumidor
  não identificado, se houver regra.

**`POST /confirmar`** — mesma entrada (+ `forma_pagamento` opcional no NF-e/NFC-e). Revalida e cria
a emissão chamando o **mesmo caminho de criação** que os endpoints atuais usam (extrair o corpo de
`emitir_manual` e de `criar_emissao_nfe` para funções de serviço chamadas pelos dois lados, sem
duplicar). Devolve a emissão criada.

**Conta valor → quantidade (NF-e/NFC-e)** — *decisão do Claude, após revisão*:
- `quantidade = round(valor / preço_cadastrado, 4)` (ROUND_HALF_UP; qCom tem 4 casas).
- `valor_unitario = round(valor / quantidade, 10)`: vUnCom exato, de forma que
  `quantidade × valor_unitario` arredonda **sempre** para o valor digitado. Não dependemos da
  tolerância de R$ 0,01 da SEFAZ, que ainda não foi verificada em homologação.
- Isso exige:
  - `itens_emissao_nfe.valor_unitario` passar para Numeric(21,10);
  - `nfe_core/nfe.py` (`vUnCom`/`vUnTrib`, hoje `.4f`) emitir até 10 casas sem zeros à direita
    desnecessários, respeitando o XSD;
  - o DANFE NF-e e o DANFE NFC-e mostrarem o valor unitário de forma legível;
  - a tela completa de NF-e continuar igual (preço com 4 casas é caso particular).
- Hoje `nfe_builder.py:155` recalcula `valor_total = round2(qtd × vUnit)`. Com o vUnCom exato, o
  recálculo dá o valor digitado. Teste obrigatório com preço alto (R$ 1.234,56) e valor quebrado
  (R$ 100,00), conferindo `vProd` no XML.
- Unidade indivisível: fração é aceita sempre (decisão do usuário, ver abaixo).

**Padrões da operação na simplificada (não perguntados ao usuário)**, iguais aos defaults das
telas atuais (`EmissaoNfePage`):
- NF-e: natureza "VENDA DE MERCADORIA", indPres 1, frete 9, CFOP padrão do produto.
- NFC-e: indPres 1, frete 9, cliente opcional (consumidor não identificado).
- `forma_pagamento`: o mesmo default da tela atual de cada modelo, editável na conferência.

**Validação na prévia** (*decisão do Claude*): a prévia faz um **ensaio** da montagem real.
- NFS-e: `montar_dps_data` com série/número fictícios.
- NF-e/NFC-e: `montar_nfe_data`, refatorado para rodar sem número reservado nem assinatura.
- Os `ValueError` do builder viram itens de `erros`: razão social, endereço do emitente,
  IBGE/UF, produto com ST etc.
- `/opcoes` esconde a NFC-e quando a UF da empresa não está em `URLS_NFCE_POR_UF` (hoje só AP) e
  esconde os produtos que o builder recusa de saída (ex.: `eh_substituicao_tributaria`).

**Idempotência** (*decisão do Claude*): `/confirmar` recebe `chave_idempotencia` (uuid gerado pela
tela a cada nota e, no futuro, pelo WhatsApp a cada conversa). Para isso, `emissoes` e
`emissoes_nfe` ganham uma coluna `chave_idempotencia`, com índice único parcial por empresa. Se a
mesma chave chegar de novo, o endpoint devolve a emissão já criada, sem reservar outro número. O
botão também fica desabilitado enquanto a chamada está em andamento.

**Tomador** (*decisão do Claude*):
- NFS-e: cliente obrigatório, como na emissão avulsa atual.
- A função de criação compartilhada grava `Emissao.cliente_id` (hoje `emitir_manual` não grava) e
  as colunas `tomador_*`.
- A etapa Cliente permite cadastro rápido inline, reaproveitando o que a `EmissaoAvulsaPage` já faz.

### 5. Nota simplificada — tela

Rota `/nota-simplificada`, no topo do menu ("Emitir nota"). Um passo por vez, com botão voltar:

```
[1 Tipo] → [2 Item] → [3 Valor] → [4 Cliente] → [5 Conferir] → Emitida ✓
```
- **Tipo:** só se `opcoes.tipos` tiver mais de um. Botões grandes: "Nota de serviço",
  "NF-e", "Cupom (NFC-e)".
- **Item:** só se o tipo tiver mais de um item. Lista de botões com nome (e preço, no NF-e/NFC-e).
- **Valor:** campo único em R$, teclado numérico no celular.
- **Cliente:** busca nos clientes da empresa (mesmo componente usado na emissão avulsa ou na NF-e).
  Na NFC-e, há o botão "Consumidor não identificado".
- **Conferir:** chama `/previa` e mostra o resumo; na NF-e/NFC-e, um seletor de forma de pagamento.
  Erros aparecem aqui com link para corrigir (ex.: completar o cadastro do cliente). Botão
  "Confirmar e emitir" chama `/confirmar`.
- **Fim:** mostra número e status, com links "Emitir outra" e "Ver nota".
- Layout pensado para celular primeiro (coluna única, botões largos), no estilo visual atual.

## Restrições

- Postgres + alembic; testes pytest contra o Postgres de teste (ver os challenges sobre paralelismo
  e recuperação em `.claude/challenges/`).
- E2E Playwright pela CLI, contra build + preview, nunca contra o dev server.
- Multiempresa: toda consulta filtra por `contexto.empresa_id` (há `tests/test_tenant_isolation.py`;
  estender para `servicos` e `emissao-simplificada`).
- Spedy congelada: só a troca de origem dos campos.

## Unidade indivisível (decisão do usuário, 2026-12-08)

- Aceitar quantidade fracionada para qualquer unidade (R$ 100 num item de R$ 120 em UN → 0,8333
  UN). Sem lista de unidades indivisíveis nem bloqueio na prévia.

Design aprovado pelo usuário em 2026-12-08.

## Deixado para o builder

- Nome exato dos helpers, onde extrair a criação compartilhada de emissões.
- Ampliar `valor_unitario` ou recusar no caso do preço alto (ver §4), com teste.
- Ordem dos commits, desde que a migração 2 (drop das colunas) venha depois de todo o código migrado.
