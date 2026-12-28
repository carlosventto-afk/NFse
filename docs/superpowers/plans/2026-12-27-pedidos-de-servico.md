# Pedidos de Serviço Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tela de Pedidos de Serviço (aprovar/recusar vendas da Stone em fila) e modo de emissão por empresa (manual/automático).

**Architecture:** Pedido = `Emissao` NFS-e em `aguardando_emissao` (sem tabela nova). Um serviço `criar_pedido_servico` cria o pedido e, no modo automático, já o aprova. Aprovar reserva série/número e põe `pendente` (o worker emite). Recusar muda para o novo status `recusado` (a linha permanece, preservando a idempotência por `stone_charge_id`). Router novo `/api/pedidos-servico`; página React nova.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, pytest (Postgres embutido), React/Vite, Playwright (build + preview, porta 4183).

**Spec:** `docs/superpowers/specs/2026-12-27-pedidos-de-servico-design.md`

## Global Constraints

- Isolamento por `empresa_id` em todo endpoint (`get_empresa_ativa`); pedido de outra empresa = 404/pulado.
- `StatusEmissao` é `String(40)` no banco (sem enum PG): novo valor **não** exige migração de tipo.
- Pedido recusado nunca é apagado (idempotência por `(empresa_id, stone_charge_id)`).
- Série/número do pedido só são reservados na aprovação (`reservar_proximo_numero` em `app/numeracao.py`, o chamador commita).
- Alterar o modo exige papel admin da empresa (`exigir_admin_empresa`); aprovar/recusar/editar vale para operador.
- Mensagens ao usuário em português com acentos no frontend; erros de API em português.
- Playwright: só build + preview, nunca dev server. Commits convencionais, rodapé `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`, sem push.

## Review Focus

- Pedido sem número aprovado pelos endpoints antigos `/emissoes/{id}/emitir` e `/emitir-lote`: deve reservar número (nunca chegar ao worker com `numero` nulo).
- Aprovar duas vezes o mesmo pedido (ou em lote com repetidos): só o primeiro conta; segundo é "pulado" e não consome número.
- Reimportar o mesmo CSV depois de recusar um pedido: o item continua ignorado como já existente.
- Pedido `recusado`: não aparece em `GET /emissoes` sem filtro de status, não pode ser excluído (409) nem emitido pelos endpoints antigos.
- `PATCH` com `cliente_id` de outra empresa ou inexistente: 422; com pedido fora de `aguardando_emissao`: 409.

---

### Task 1: Modelo, migração e serviço de criação de pedido

**Files:**
- Modify: `app/models.py` (`StatusEmissao`, `Empresa`)
- Create: `alembic/versions/c4e9a1d7b358_modo_emissao_stone.py` (down_revision `b2d8f4a6c917`; confirmar com `alembic heads` que continua sendo o único head)
- Create: `app/pedidos_servico.py`
- Modify: `app/routers/emissoes.py` (importação CSV ~linhas 415-444; `listar_emissoes`; `_pode_excluir`; `/emitir`; `/emitir-lote`)
- Test: `tests/test_pedidos_servico_servico.py`; ajustar `tests/test_emissoes_csv.py`, `tests/test_emissoes_emitir.py` e `tests/test_emissoes_exclusao.py` se algum assert depender do número reservado na criação

**Interfaces:**
- Produces:
  - `StatusEmissao.recusado = "recusado"`
  - `Empresa.modo_emissao_stone: Mapped[str]` (`"manual"` | `"automatico"`, `server_default="manual"`, not null)
  - `async def criar_pedido_servico(session: AsyncSession, empresa: Empresa, *, origem: OrigemEmissao, cliente_id: uuid.UUID, stone_charge_id: str | None, descricao: str, valor: Decimal, competencia: date, data_vencimento: date | None, produto: str | None, tipo_produto: str | None, bandeira: str | None, codigo_autorizacao: str | None, dh_emi_original: datetime | None, criada_por_usuario_id: uuid.UUID | None) -> Emissao` — adiciona à sessão (sem commit); status `aguardando_emissao`, `serie`/`numero` nulos; se `empresa.modo_emissao_stone == "automatico"` chama `aprovar_pedido`.
  - `async def aprovar_pedido(session: AsyncSession, emissao: Emissao) -> bool` — só age se `status == aguardando_emissao`: reserva série/número, `status=pendente`, `erros=None`, zera `tentativas_reemissao`/`proxima_tentativa_em`; devolve `False` (sem consumir número) se o status não for elegível. Sem commit.
  - `async def garantir_numero(session, emissao) -> None` — reserva série/número só se `emissao.numero is None`.

- [ ] **Step 1: Write failing tests** em `tests/test_pedidos_servico_servico.py` (chamando as funções direto com `db_session` e `criar_empresa_titular` de `tests/apoio.py`): `test_pedido_nasce_aguardando_sem_numero` (status aguardando, `numero is None`, `empresa.proximo_numero` inalterado); `test_modo_automatico_nasce_pendente_com_numero`; `test_aprovar_duas_vezes_consome_um_numero` (segunda chamada devolve `False`, `proximo_numero` avançou uma vez); `test_aprovar_ignora_status_nao_aguardando` (autorizada → `False`).
- [ ] **Step 2: Run** `pytest tests/test_pedidos_servico_servico.py -v` → FAIL (módulo ausente).
- [ ] **Step 3: Implement** modelo, migração (`add_column empresas.modo_emissao_stone String(12) server_default 'manual' not null`) e `app/pedidos_servico.py`.
- [ ] **Step 4: Write failing tests** em arquivo `tests/test_pedidos_servico_integracao.py`: (a) `POST /api/emissoes/csv/confirmar` (reaproveitar o CSV de `tests/test_emissoes_csv.py`) cria pedidos com `numero is None`, e com a empresa em `automatico` cria `pendente` numerados; (b) `POST /{id}/emitir` e `/emitir-lote` em pedido sem número deixam `numero` preenchido e `pendente`; (c) `GET /api/emissoes` sem filtro omite `recusado`, com `?status=recusado` lista; (d) `DELETE /api/emissoes/{id}` e `/excluir-lote` de `recusado` → 409 / "puladas"; (e) `/emitir` de `recusado` → 409; (f) reimportar o mesmo CSV com um item `recusado` → item ignorado como `ja_emitida_anteriormente`.
- [ ] **Step 5: Run** → FAIL. **Step 6: Implement** em `emissoes.py`: importação CSV passa a usar `criar_pedido_servico` (remover a reserva na criação); `/emitir` e `/emitir-lote` chamam `garantir_numero` antes de `pendente`; `listar_emissoes` sem `status` filtra `status != recusado`; `_pode_excluir` e `excluir-lote` negam `recusado`.
- [ ] **Step 7: Run** `pytest tests/test_pedidos_servico_servico.py tests/test_pedidos_servico_integracao.py tests/test_emissoes_csv.py tests/test_emissoes_emitir.py tests/test_emissoes_exclusao.py tests/test_dashboard.py -q` → todos passam; `alembic heads` mostra um único head.
- [ ] **Step 8: Commit** `feat: pedidos de servico nascem sem numero e recusado fica fora das listas`.

---

### Task 2: API `/api/pedidos-servico`

**Files:**
- Create: `app/routers/pedidos_servico.py`; registrar em `app/main.py`
- Modify: `app/schemas.py`
- Test: `tests/test_pedidos_servico_endpoint.py`

**Interfaces:**
- Consumes: `aprovar_pedido`, `StatusEmissao.recusado`, `Empresa.modo_emissao_stone` (Task 1).
- Produces (schemas em `app/schemas.py`): `PedidoServicoOut` (id, status, valor, descricao, data_vencimento, competencia, produto, tipo_produto, bandeira, codigo_autorizacao, stone_charge_id, cliente_id, cliente_nome `str|None`, criada_em); `PedidoServicoAtualizarIn(cliente_id: uuid|None, descricao: str|None 1..2000)`; `PedidosIdsIn(ids: list[uuid], min 1, max 500)`; `PedidosLoteOut(processadas: int, puladas: int)`; `ConfiguracaoPedidosIn/Out(modo_emissao: Literal["manual","automatico"])`.
- Endpoints (todos com `get_empresa_ativa`, só `origem` csv/stone, nunca outras origens):
  - `GET /api/pedidos-servico?status=aguardando|recusado` (padrão `aguardando`; ordena `data_vencimento` e `criada_em`) → `list[PedidoServicoOut]`
  - `PATCH /api/pedidos-servico/{id}` → 404 outra empresa; 409 se não `aguardando_emissao`; 422 se `cliente_id` não é da empresa
  - `POST /api/pedidos-servico/aprovar` e `/recusar` (`PedidosIdsIn` → `PedidosLoteOut`); aprovar commita uma vez e deduplica ids; recusar só age em `aguardando_emissao`
  - `POST /api/pedidos-servico/reabrir` (`PedidosIdsIn`: `recusado` → `aguardando_emissao`)
  - `GET /api/pedidos-servico/configuracao` (qualquer papel) e `PUT /api/pedidos-servico/configuracao` (`exigir_admin_empresa`)

- [ ] **Step 1: Write failing tests** em `tests/test_pedidos_servico_endpoint.py` (padrão de `tests/test_emissoes_emitir.py`: override de `get_db`, `criar_token`): `test_lista_so_aguardando_da_propria_empresa`; `test_lista_recusados_com_filtro`; `test_patch_vincula_cliente_e_descricao`; `test_patch_cliente_de_outra_empresa_422`; `test_patch_fora_de_aguardando_409`; `test_aprovar_em_bloco_reserva_numeros_distintos_e_pula_repetidos` (ids `[a, a, b]` → `processadas=2, puladas=1`); `test_aprovar_de_outra_empresa_conta_como_pulada`; `test_recusar_mantem_linha_e_nao_gasta_numero`; `test_reabrir_recusado_volta_a_aguardando`; `test_operador_aprova_mas_so_admin_altera_modo` (operador PUT → 403); `test_configuracao_valor_invalido_422`.
- [ ] **Step 2: Run** `pytest tests/test_pedidos_servico_endpoint.py -v` → FAIL.
- [ ] **Step 3: Implement** router e schemas conforme Interfaces.
- [ ] **Step 4: Run** o arquivo → passa; `pytest -k "emissoes or pedidos or empresas" -q` sem regressões.
- [ ] **Step 5: Commit** `feat: api de pedidos de servico (listar, editar, aprovar, recusar, modo)`.

---

### Task 3: Frontend — tela Pedidos de Serviço

**Files:**
- Create: `frontend/src/api/pedidosServico.ts`, `frontend/src/pages/PedidosServicoPage.tsx`
- Modify: `frontend/src/App.tsx` (rota `/pedidos-servico`), `frontend/src/components/Layout.tsx` (item "Pedidos de Serviço", ícone `ClipboardList` do lucide, termos `stone vendas aprovar pedido fila`), `frontend/src/lib/status.ts` (`recusado: "Recusado"`, classe `cancelada`, cor de cancelada), `frontend/src/api/types.ts`

**Interfaces:**
- Consumes: endpoints da Task 2; `apiFetchJson`, `PainelLateral`, `CabecalhoPagina`, `ClientesPage` API de clientes (`frontend/src/api/clientes.ts`) para o seletor de cliente.
- Produces: `listarPedidos(status)`, `atualizarPedido(id, {cliente_id, descricao})`, `aprovarPedidos(ids)`, `recusarPedidos(ids)`, `reabrirPedidos(ids)`, `obterConfiguracao()`, `salvarConfiguracao(modo)` em `pedidosServico.ts`; tipo `PedidoServico`.

- [ ] **Step 1: Write failing e2e** `frontend/e2e/pedidos-servico.spec.ts` (API simulada como em `formas-pagamento.spec.ts`): lista mostra 3 pedidos; selecionar 2 + "Aprovar selecionados" envia `POST /aprovar` com os 2 ids e remove-os da lista com aviso "2 pedidos aprovados"; "Recusar" individual envia `/recusar`; aba "Recusados" lista e permite "Reabrir"; painel lateral salva cliente e descrição (`PATCH`); troca do modo "Automática" chama `PUT /configuracao` (admin) e o seletor fica desabilitado para operador; erro 409 do PATCH aparece em texto (usar `mensagemDoDetalhe`).
- [ ] **Step 2: Run** `cd frontend && npx playwright test e2e/pedidos-servico.spec.ts` (build + preview como nos demais specs) → FAIL.
- [ ] **Step 3: Implement** página: tabela com checkbox por linha e "selecionar todos", colunas data, valor, bandeira, produto, cliente, ações (Editar, Recusar, Aprovar); abas Aguardando/Recusados; seletor do modo no cabeçalho com texto de ajuda ("Automática: vendas novas já são emitidas"); contador de aguardando no item de menu.
- [ ] **Step 4: Run** `npx tsc -b`, `npm run build`, e o spec novo + `visual.spec.ts` → passam.
- [ ] **Step 5: Commit** `feat(frontend): tela de pedidos de servico com aprovacao em bloco`.

---

### Task 4: Fechamento

**Files:**
- Modify: `docs/BACKLOG.md` (registrar: entrega 1 concluída; entregas 2 e 3 pendentes)
- Modify: `frontend/src/pages/ImportarCsvPage.tsx` (link pós-importação aponta para `/pedidos-servico`)
- Modify: `frontend/src/pages/PainelPage.tsx` (tile "aguardando" aponta para `/pedidos-servico`)

- [ ] **Step 1:** Ajustar os dois links; atualizar e2e que dependam do destino antigo (`frontend/e2e/*.ts` que mencionem `status=aguardando_emissao`).
- [ ] **Step 2:** Rodar `pytest -q` (esquema de teste limpo: se aparecer `DependentObjectsStillExistError`, recriar o schema do Postgres embutido) e `npx playwright test` completo → verde.
- [ ] **Step 3: Commit** `docs: backlog das entregas 2 e 3 e links para pedidos de servico`.
- [ ] **Step 4:** Avisar o usuário que o deploy é manual no Easypanel (sem cache) e que há migração nova (`modo_emissao_stone`); conferir bundle e `/openapi.json` no ar só após ele confirmar o deploy.

## Desvio do design (para revisão)
O modo de emissão é alterado na própria tela de Pedidos de Serviço (`PUT /api/pedidos-servico/configuracao`), e não na tela de dados da empresa: o endpoint de edição da empresa é um formulário único grande, e separar evita arriscar regressões nele.
