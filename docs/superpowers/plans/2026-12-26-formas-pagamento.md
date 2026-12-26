# Cadastro de formas de pagamento Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cadastro por empresa de formas de pagamento que alimenta a emissão de NF-e/NFC-e, com dados de cartão no XML.

**Architecture:** Tabela `formas_pagamento` isolada por empresa (mesmo padrão de `produtos`). A emissão recebe `forma_pagamento_id`, resolve no backend e grava uma cópia (tPag, nome, CNPJ da credenciadora, bandeira) na `EmissaoNfe`, que o worker passa ao builder do XML. Frontend ganha uma página de cadastro e o select da emissão passa a listar as formas da empresa.

**Tech Stack:** FastAPI + SQLAlchemy async + Alembic, lxml (nfe_core), React + Vite + Playwright (e2e com API simulada).

**Spec:** `docs/superpowers/specs/2026-12-26-formas-pagamento-design.md`

## Global Constraints

- Trabalho na branch `master`; um commit por tarefa, conventional commits, rodapé `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Sem push.
- Uma forma de pagamento por nota. Sem pagamento dividido, troco, `cAut` nem TEF.
- `codigo_tpag` validado contra `FORMAS_PAGAMENTO_NFE` ([app/schemas.py](../../../app/schemas.py)); `nome` de 2 a 60 caracteres (limites do `xPag`).
- `cnpj_credenciadora` (14 dígitos) e `bandeira` (`tBand`: 01 Visa, 02 Mastercard, 03 Amex, 04 Sorocred, 05 Diners, 06 Elo, 07 Hipercard, 08 Aura, 09 Cabal, 99 Outros) só existem para `tPag` 03/04 e só valem juntos.
- XML: `<card>` com `tpIntegra=1`+`CNPJ`+`tBand` quando ambos cadastrados; senão `tpIntegra=2`. `tPag=99` usa o nome cadastrado como `xPag`.
- Nota emitida guarda cópia: editar o cadastro depois não a altera.
- Chamada sem `forma_pagamento_id` (só `forma_pagamento`) continua funcionando como hoje.
- Testes de backend: `python -m pytest <arquivo> -q`. Se o Postgres embutido (`tests/.pgserver-data`) travar na subida, subir com `pg_ctl` e `-t 120` antes (ver a sessão de 26/12). Front: `npm run build` em `frontend/`; e2e via build + preview, nunca contra o dev server.
- Os padrões (Dinheiro, Crédito, Débito, PIX, Boleto, Outros) são criados **preguiçosamente** na primeira listagem da empresa (decisão do plano, substitui "migração + criação de empresa" do spec: mesmo resultado, sem tocar nos dois caminhos de criação de empresa).

## Review Focus

- CNPJ sem bandeira (ou o inverso) → 422; CNPJ/bandeira em forma que não é 03/04 → 422. Testado na Tarefa 2.
- Nome duplicado na mesma empresa → 409. Tarefa 2.
- Duas listagens seguidas de empresa nova não duplicam os padrões. Tarefa 2.
- `forma_pagamento_id` de outra empresa ou inativa → 422 (nunca vaza dado entre empresas). Tarefa 3.
- Editar o cadastro depois da emissão não muda a nota já gravada. Tarefa 3.
- Forma `99` com nome acentuado ("Vale-presente São João") gera `xPag` válido no XSD. Tarefa 1.

---

### Task 1: XML do cartão e `xPag` com nome cadastrado

**Files:**
- Modify: `nfe_core/nfe.py` (`NfeData` ~l.210; bloco `pag` ~l.776)
- Test: `tests/test_nfe_core_schema.py`

**Interfaces:**
- Produces: três campos novos em `NfeData`, todos `str | None = None`: `pag_nome`, `pag_cnpj_credenciadora`, `pag_bandeira`.

- [ ] **Step 1: Testes que falham** em `tests/test_nfe_core_schema.py`: `test_cartao_cadastrado_vai_como_integrado` (`nfe_data(forma_pagamento="03", pag_cnpj_credenciadora="11222333000181", pag_bandeira="02")` → `card/tpIntegra == "1"`, `card/CNPJ == "11222333000181"`, `card/tBand == "02"`, ordem dos filhos `tpIntegra, CNPJ, tBand`, passa em `validar_nfe` após `sign_nfe`); `test_cartao_com_so_um_dos_dados_cai_em_nao_integrado` (só CNPJ → `tpIntegra == "2"` e sem `CNPJ`); `test_pagamento_outros_usa_nome_cadastrado_como_xpag` (`forma_pagamento="99"`, `pag_nome="Vale-presente São João"` → `xPag == "Vale-presente São João"`, passa no schema); `test_pagamento_outros_sem_nome_continua_outros` (`xPag == "Outros"`).
- [ ] **Step 2: Rodar** `python -m pytest tests/test_nfe_core_schema.py -q`; falha por campo desconhecido.
- [ ] **Step 3: Implementar** os três campos em `NfeData` e, no bloco `pag`: `xPag` = `_limpo(data.pag_nome, 60)` se houver, senão `"Outros"`; `card` com `tpIntegra=1` + `CNPJ` (`_digits`) + `tBand` só se `pag_cnpj_credenciadora` e `pag_bandeira` vierem juntos, senão `tpIntegra=2`.
- [ ] **Step 4: Rodar** o mesmo arquivo; tudo passa.
- [ ] **Step 5: Commit** `feat(nfe): card integrado e xPag com nome da forma cadastrada`.

### Task 2: Modelo, migração e API de formas de pagamento

**Files:**
- Create: `alembic/versions/<nova>_formas_pagamento.py` (`down_revision = "d3f8b2c6a710"`, único head atual; conferir com `alembic heads`)
- Create: `app/routers/formas_pagamento.py`
- Modify: `app/models.py` (modelo `FormaPagamento`), `app/schemas.py`, `app/main.py` (registrar router com `prefix="/api"`)
- Test: `tests/test_formas_pagamento_endpoint.py` (mesmo estilo de `tests/test_produtos_endpoint.py`, com `criar_empresa_e_token`)

**Interfaces:**
- Produces: modelo `FormaPagamento(id: UUID, empresa_id: UUID FK, nome: str(60), codigo_tpag: str(2), cnpj_credenciadora: str(14)|None, bandeira: str(2)|None, ativo: bool=True)` com `UniqueConstraint(empresa_id, nome)`; schemas `FormaPagamentoIn` (campos acima menos id/ativo; mais `ativo: bool = True` só no `FormaPagamentoAtualizarIn`) e `FormaPagamentoOut`; `async def garantir_formas_padrao(session, empresa_id) -> None` no router, que insere os 6 padrões (`01` Dinheiro, `03` Cartão de crédito, `04` Cartão de débito, `17` PIX, `15` Boleto bancário, `99` Outros) se a empresa não tem nenhuma forma, usando `INSERT ... ON CONFLICT DO NOTHING`. Rotas: `GET /formas-pagamento` (chama `garantir_formas_padrao`, ordena por nome), `POST` (201), `PUT /{id}`, `DELETE /{id}` (inativa, 204).

- [ ] **Step 1: Testes que falham** em `tests/test_formas_pagamento_endpoint.py`: listar empresa nova devolve os 6 padrões e uma segunda listagem continua com 6; criar "Cartão Stone crédito" (`03`, CNPJ `11222333000181`, bandeira `02`) → 201; nome duplicado → 409; CNPJ sem bandeira → 422; bandeira em `codigo_tpag="17"` → 422; `codigo_tpag="42"` → 422; nome de 1 caractere → 422; PUT altera e inativa; GET/PUT de forma de outra empresa → 404/lista só a própria.
- [ ] **Step 2: Rodar** o arquivo; falha (404 nas rotas).
- [ ] **Step 3: Implementar** modelo, migração (tabela + unique), schemas (validação cruzada em `model_validator`, CNPJ só dígitos, bandeira ∈ tabela acima) e router no padrão de [app/routers/produtos.py](../../../app/routers/produtos.py). `IntegrityError` → 409.
- [ ] **Step 4: Rodar** o arquivo e `python -m alembic heads` (um só head); passa.
- [ ] **Step 5: Commit** `feat: cadastro de formas de pagamento por empresa (api)`.

### Task 3: Emissão usa a forma cadastrada e grava a cópia

**Files:**
- Create: `alembic/versions/<nova>_emissao_nfe_dados_pagamento.py` (down_revision = migração da Tarefa 2)
- Modify: `app/models.py` (`EmissaoNfe`: `nome_pagamento: str(60)|None`, `cnpj_credenciadora: str(14)|None`, `bandeira_pagamento: str(2)|None`), `app/schemas.py` (`EmissaoNfeIn.forma_pagamento_id: uuid.UUID | None = None`; `EmissaoNfeOut` ganha `nome_pagamento`, `cnpj_credenciadora`, `bandeira_pagamento` e `forma_pagamento_id` não), `app/routers/emissoes_nfe.py` (criação ~l.219 e correção ~l.433), `app/adapters/nfe_builder.py` (`DadosOperacao` + repasse a `NfeData`), `app/worker.py` (~l.773)
- Test: `tests/test_emissoes_nfe_endpoint.py`, `tests/test_emissoes_nfe_corrigir.py`, `tests/test_nfe_builder.py`

**Interfaces:**
- Consumes: `FormaPagamento` da Tarefa 2; `pag_nome`/`pag_cnpj_credenciadora`/`pag_bandeira` da Tarefa 1.
- Produces: `async def resolver_forma_pagamento(session, empresa_id, dados) -> dict` em `app/routers/emissoes_nfe.py`, devolvendo `{forma_pagamento, nome_pagamento, cnpj_credenciadora, bandeira_pagamento}` (com id: dados da forma ativa da empresa, senão 422 "Forma de pagamento não encontrada ou inativa"; sem id: `{forma_pagamento: dados.forma_pagamento, demais: None}`). `DadosOperacao` ganha `nome_pagamento`, `cnpj_credenciadora`, `bandeira_pagamento` (`str | None = None`).

- [ ] **Step 1: Testes que falham**: emissão com `forma_pagamento_id` de cartão grava as 4 colunas e `forma_pagamento == "03"`; id de outra empresa → 422; id inativo → 422; sem id segue gravando só `forma_pagamento`; editar a forma (PUT) depois não muda a emissão já gravada; corrigir nota rejeitada com novo id atualiza as colunas; `test_nfe_builder.py`: `DadosOperacao` com CNPJ+bandeira chega a `NfeData.pag_*`.
- [ ] **Step 2: Rodar** os três arquivos; falham.
- [ ] **Step 3: Implementar** migração (3 colunas nulas), `resolver_forma_pagamento`, uso nas duas rotas e repasse worker → `DadosOperacao` → `NfeData`.
- [ ] **Step 4: Rodar** os três arquivos mais `tests/test_nfe_core_schema.py`; passam.
- [ ] **Step 5: Commit** `feat: emissao de nfe/nfce usa a forma de pagamento cadastrada`.

### Task 4: Frontend — página de cadastro e seleção na emissão

**Files:**
- Create: `frontend/src/api/formasPagamento.ts`, `frontend/src/pages/FormasPagamentoPage.tsx`, `frontend/e2e/formas-pagamento.spec.ts`
- Modify: `frontend/src/api/types.ts`, `frontend/src/api/emissoesNfe.ts` (envia `forma_pagamento_id`), `frontend/src/App.tsx` (rota `/formas-pagamento`), `frontend/src/components/Layout.tsx` (item após Produtos, ícone `CreditCard` do lucide-react), `frontend/src/pages/EmissaoNfePage.tsx` (select ~l.557-562; estado `pagamento` ~l.94/143/231), `frontend/src/lib/nfe.ts` (`PAGAMENTO` e a tabela de bandeiras `BANDEIRAS: Array<[string, string]>`)

**Interfaces:**
- Consumes: `/api/formas-pagamento` e `forma_pagamento_id` das Tarefas 2–3.
- Produces: `listarFormasPagamento()`, `criarFormaPagamento(dados)`, `atualizarFormaPagamento(id, dados)`, `inativarFormaPagamento(id)`; tipo `FormaPagamento`.

- [ ] **Step 1: Teste e2e que falha** em `frontend/e2e/formas-pagamento.spec.ts` (API simulada no estilo de `trocar-empresa.spec.ts`): a página lista os padrões; cadastrar cartão com CNPJ e bandeira envia o corpo certo no POST; erro 422 da API aparece com o nome do campo; na emissão o select mostra as formas ativas e o POST da nota leva `forma_pagamento_id`.
- [ ] **Step 2: Rodar** `npx playwright test e2e/formas-pagamento.spec.ts` contra build+preview; falha.
- [ ] **Step 3: Implementar** API client, página (lista + painel lateral no padrão de `ProdutosPage.tsx`; campos CNPJ/bandeira só quando o código é 03/04), rota, menu, e o select da emissão alimentado pela API. Estado do select guarda o `id` da forma; ao corrigir nota rejeitada, pré-selecionar pela forma de mesmo `nome` ou, na falta, a primeira de mesmo `codigo_tpag`. Se o rascunho guarda o estado do formulário, incluir o id no que ele salva (conferir o schema de rascunho).
- [ ] **Step 4: Rodar** `npm run build` e o e2e; passam.
- [ ] **Step 5: Commit** `feat(frontend): tela de formas de pagamento e selecao na emissao`.

### Task 5: Fechamento

**Files:**
- Modify: `docs/superpowers/specs/2026-12-26-formas-pagamento-design.md` (trocar "migração cria os padrões" por "criados na primeira listagem da empresa")

- [ ] **Step 1:** Rodar `python -m pytest tests -q -k "pagamento or nfe or nfce or danfe or produtos"` e `npm run build`; relatar o resultado como veio.
- [ ] **Step 2: Commit** `docs: spec de formas de pagamento reflete criacao preguicosa dos padroes`.
