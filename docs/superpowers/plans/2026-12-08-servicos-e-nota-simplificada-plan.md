# Múltiplos serviços + nota simplificada — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cada empresa passa a cadastrar N serviços de NFS-e, e uma tela de nota simplificada
(tipo → item → valor → cliente → conferir → confirmar) passa a emitir NFS-e, NF-e e NFC-e.

**Architecture:** Nova tabela `servicos` recebe os 9 campos fiscais de serviço da `empresas`; quem
monta NFS-e (DPS direta e Spedy) lê do serviço da nota. A criação de emissões sai dos routers para
`app/criacao_emissoes.py`, e o fluxo simplificado (`app/emissao_simplificada.py`) chama essa
camada. Assim a mesma lógica serve à tela e, depois, ao WhatsApp.

**Tech Stack:** FastAPI + SQLAlchemy async + alembic + Postgres; pytest; React 18 + Vite + TS;
Playwright CLI (capturas visuais com API mockada).

**Spec:** [docs/superpowers/specs/2026-12-08-servicos-e-nota-simplificada-design.md](../specs/2026-12-08-servicos-e-nota-simplificada-design.md)

## Global Constraints

- **Nunca** rodar dois `pytest` ao mesmo tempo: a fixture faz drop/create no mesmo banco
  (`.claude/challenges/2026-12-04-...`). Durante uma task, rodar só os arquivos afetados; a suíte
  completa (~11 min) só no fim da Fase 1.
- Os testes usam `create_all` dos models, não alembic. Toda migration é verificada à parte:
  `alembic upgrade head` → `alembic downgrade -1` → `alembic upgrade head` num banco descartável
  (`nfse_migr`, criado e apagado pela própria task).
- Head atual do alembic: `e5c2a7b9d436`.
- Multiempresa: toda consulta filtra por `contexto.empresa_id`; um id de outra empresa responde 404.
- Spedy congelada: em `spedy_payload.py` só muda a origem dos campos (de `empresa` para `servico`).
- Playwright: só pela CLI (`npx playwright test`), sempre contra build + preview (a config já faz
  isso), nunca contra o dev server.
- Textos de tela em português com acentos; código e identificadores sem acento, como no projeto.
- Commit ao fim de cada task, em conventional commits, com a linha
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Sem push.
- A **Fase 2** (Task 10) só roda depois que a Fase 1 estiver em produção e estável. Não executar
  na mesma leva.

## Review Focus

1. Empresa sem nenhum serviço ativo emite NFS-e (avulsa, CSV, webhook, simplificada): espera-se 422
   com "Cadastre um serviço", sem criar linha nem reservar número. O webhook responde 422.
   → testes nas Tasks 3 e 8.
2. Dois `POST /emissao-simplificada/confirmar` com a mesma `chave_idempotencia` (toque duplo):
   espera-se uma única emissão, um único número reservado e a mesma resposta nas duas chamadas,
   inclusive na corrida (o `IntegrityError` do índice único é tratado devolvendo a existente).
   → Task 7.
3. Serviço ou produto inativado entre a tela abrir e o confirmar: 422 claro, nada criado.
   → Task 8.
4. Valor ≤ 0, com mais de 2 casas ou acima de `VALOR_MAXIMO`: 422 na prévia e no confirmar.
   → Task 8.
5. Preço do produto alterado entre a prévia e o confirmar: o confirmar recalcula a quantidade com o
   preço atual e o total continua igual ao digitado. → Task 8.

---

## Fase 1 (um deploy)

### Task 1: Model `Servico`, `Emissao.servico_id`, migration 1 e fixtures

**Files:**
- Modify: `app/models.py` (nova classe `Servico`; `Emissao.servico_id`)
- Create: `alembic/versions/<rev>_servicos.py` (down_revision `e5c2a7b9d436`)
- Modify: `tests/apoio.py`
- Test: `tests/test_models_servico.py`

**Interfaces:**
- Produces:
  - `class Servico(Base)` em `app/models.py`, `__tablename__ = "servicos"`, com as colunas do spec
    §1: `id, empresa_id, nome, codigo_tributacao, codigo_tributacao_municipal, cnae, nbs_code,
    aliquota_iss, ibs_cbs_cst, ibs_cbs_classificacao, ibs_cbs_codigo_indicador_operacao,
    descricao_padrao, padrao, ativo, criado_em`.
  - Índice único parcial `ix_servicos_empresa_padrao` em `(empresa_id)` `WHERE padrao`.
  - `Emissao.servico_id: Mapped[uuid.UUID | None]` (FK `servicos.id`).
  - `tests/apoio.py`:
    - `async def criar_servico(db_session, empresa, **overrides) -> Servico`. Por padrão,
      `nome="Serviço principal"`, `padrao=True`, campos fiscais copiados da empresa (enquanto as
      colunas existirem) e `descricao_padrao=empresa.descricao_servico_padrao`.
    - `criar_empresa_titular(..., com_servico: bool = True, ...)` chama `criar_servico` quando
      `com_servico`.

- [ ] **Step 1: Write the failing tests** em `tests/test_models_servico.py`:
  - `test_segundo_servico_padrao_na_mesma_empresa_viola_indice`: dois `Servico(padrao=True)` na
    mesma empresa → `IntegrityError` no flush.
  - `test_servicos_nao_padrao_ilimitados`: três com `padrao=False` mais um padrão → flush ok.
  - `test_criar_empresa_titular_cria_servico_padrao`: `criar_empresa_titular` → exatamente um
    `Servico` com `padrao=True`, `codigo_tributacao == "140106"` e
    `descricao_padrao == "Lavagem de roupa"`.
- [ ] **Step 2: Run** `pytest tests/test_models_servico.py -v` → FAIL (import de `Servico`).
- [ ] **Step 3: Implement** o model, a FK e os helpers de `tests/apoio.py`.
- [ ] **Step 4: Run** `pytest tests/test_models_servico.py -v` → PASS.
- [ ] **Step 5: Write the migration**:
  - upgrade: cria `servicos`.
  - `INSERT INTO servicos (...) SELECT gen_random_uuid(), id, 'Serviço principal', codigo_tributacao,
    ..., descricao_servico_padrao, true, true, now() FROM empresas`.
  - `ALTER TABLE emissoes ADD servico_id` e `UPDATE emissoes e SET servico_id = s.id FROM servicos s
    WHERE s.empresa_id = e.empresa_id AND s.padrao`.
  - downgrade: drop da coluna e da tabela.
- [ ] **Step 6: Verify migration** num banco descartável `nfse_migr`: upgrade head → downgrade -1
  → upgrade head, sem erro. Com uma empresa e uma emissão inseridas antes do upgrade, conferir que
  sai um serviço padrão e `emissoes.servico_id` preenchido. Apagar `nfse_migr` no fim.
- [ ] **Step 7: Run** `pytest tests/test_models_multiempresa.py tests/test_tenant_isolation.py -v` → PASS.
- [ ] **Step 8: Commit** `feat: tabela de servicos por empresa com migracao do servico atual`

### Task 2: NFS-e lê os dados fiscais do serviço (worker direto e Spedy)

**Files:**
- Create: `app/servicos.py`
- Modify: `app/adapters/dps_builder.py:43-73`, `app/adapters/spedy_payload.py:34-90`,
  `app/worker.py` (`processar_uma_pendente`, `_processar_pendente_spedy`)
- Test: `tests/test_adapters_dps_builder.py`, `tests/test_spedy_payload.py`, `tests/test_worker.py`,
  `tests/test_worker_spedy.py`, `tests/test_servicos_resolucao.py`

**Interfaces:**
- Consumes: `Servico`, `Emissao.servico_id`, `criar_servico` (Task 1).
- Produces:
  - `class SemServicoError(ValueError)` em `app/servicos.py`, com a mensagem
    `"Cadastre um serviço (menu Serviços) antes de emitir NFS-e"`.
  - `async def obter_servico_padrao(session, empresa_id: uuid.UUID) -> Servico`: o serviço com
    `padrao and ativo`; se não houver, levanta `SemServicoError`.
  - `async def obter_servico_da_emissao(session, emissao: Emissao) -> Servico`: usa
    `emissao.servico_id` se houver (mesmo inativo, porque a nota já foi pedida com ele); senão,
    `obter_servico_padrao`.
  - `montar_dps_data(empresa, servico: Servico, serie, numero, dados)`.
  - `montar_payload_spedy(empresa, servico: Servico, emissao, cliente=None)`.

- [ ] **Step 1: Write the failing tests**:
  - `tests/test_servicos_resolucao.py`:
    - `test_usa_servico_da_emissao`;
    - `test_sem_servico_id_usa_padrao`;
    - `test_sem_servico_ativo_levanta_SemServicoError`.
  - Em `test_adapters_dps_builder.py`, `test_ctribnac_vem_do_servico`: empresa com
    `codigo_tributacao="140106"` e serviço com `"010101"` → `dps.c_trib_nac == "010101"`. Fazer o
    mesmo para `c_nbs` e `ibs_cbs_cst`.
  - Em `test_spedy_payload.py`, `test_federal_service_code_e_iss_vem_do_servico`: a mesma ideia,
    com `issRate` e `nbsCode` vindos do serviço.
  - Em `test_worker.py`:
    - `test_worker_monta_dps_com_servico_da_emissao`: empresa com 2 serviços e emissão com
      `servico_id` do segundo → o `xml_dps` gravado contém o `cTribNac` do segundo.
    - `test_worker_sem_servico_rejeita_com_mensagem`: empresa `com_servico=False` → status
      `rejeitada` e erro contendo "Cadastre um serviço".
- [ ] **Step 2: Run** os arquivos acima → os novos testes FAIL.
- [ ] **Step 3: Implement** `app/servicos.py` e troque as leituras `empresa.<campo fiscal>` por
  `servico.<campo>` nos dois adapters. No worker, resolva o serviço dentro do `try` existente
  (`SemServicoError` é `ValueError`, então cai no `_marcar_rejeitada` atual).
- [ ] **Step 4: Atualize** as chamadas existentes dos testes dos adapters para passar um
  `Servico(...)` em memória.
- [ ] **Step 5: Run** os 5 arquivos → PASS.
- [ ] **Step 6: Commit** `refactor: nfs-e passa a ler os dados fiscais do servico da nota`

### Task 3: Origens de NFS-e gravam o serviço; criação de empresa cria o serviço padrão

**Files:**
- Modify: `app/routers/emissoes.py` (`emitir_manual`, `_processar_csv`),
  `app/routers/webhook_stone.py`, `app/schemas.py` (`EmissaoManualIn`, `EmissaoOut`),
  `scripts/criar_empresa.py`
- Test: `tests/test_emissoes_endpoint.py` (ou o arquivo atual do `/manual`; procure por
  `emissoes/manual`), `tests/test_emissoes_csv.py`, `tests/test_webhook_stone.py`,
  `tests/test_criar_empresa.py`

**Interfaces:**
- Consumes: `obter_servico_padrao`, `SemServicoError` (Task 2).
- Produces:
  - `EmissaoManualIn.servico_id: uuid.UUID | None = None` e
    `EmissaoManualIn.cliente_id: uuid.UUID | None = None`.
  - `EmissaoOut.servico_id: uuid.UUID | None`.
  - `scripts/criar_empresa.criar_empresa(...)` mantém a assinatura atual e cria também o
    `Servico(nome="Serviço principal", padrao=True)` com os campos recebidos.

- [ ] **Step 1: Write the failing tests**:
  - `/manual`:
    - `test_manual_sem_servico_id_grava_padrao`;
    - `test_manual_com_servico_id_grava_esse`;
    - `test_manual_servico_de_outra_empresa_404`;
    - `test_manual_servico_inativo_422`;
    - `test_manual_empresa_sem_servico_422_nao_reserva_numero` (`proximo_numero` inalterado);
    - `test_manual_com_cliente_id_grava_cliente_id_e_tomador`.
  - CSV: `test_csv_confirmar_grava_servico_padrao_e_descricao_dele`, conferindo que a descrição
    começa com `servico.descricao_padrao`; e `test_csv_confirmar_sem_servico_422`.
  - Webhook: `test_webhook_grava_servico_padrao` e `test_webhook_sem_servico_422`.
  - `test_criar_empresa.py`: `test_criar_empresa_cria_servico_padrao`.
- [ ] **Step 2: Run** os arquivos → os novos testes FAIL.
- [ ] **Step 3: Implement**:
  - Resolva o serviço **antes** de `reservar_proximo_numero`.
  - `SemServicoError` vira `HTTPException(422, str(exc))`.
  - Na `/manual`, quando vier `cliente_id`, valide que o cliente pertence à empresa e está ativo,
    e copie para `tomador_*` os dados do cliente quando os campos vierem vazios.
- [ ] **Step 4: Run** os arquivos → PASS.
- [ ] **Step 5: Commit** `feat: emissoes de nfs-e registram o servico usado`

### Task 4: CRUD `/servicos` e saída dos campos de serviço da empresa

**Files:**
- Create: `app/routers/servicos.py`; registrar em `app/main.py`
- Modify: `app/schemas.py` (`ServicoIn`, `ServicoOut`; remover os 9 campos de
  `EmpresaDetalheOut`), `app/routers/empresas.py` (`editar_minha_empresa` deixa de ler e gravar os
  9 campos; `criar_empresa_via_api` continua recebendo e repassando para `criar_empresa`)
- Test: `tests/test_servicos_endpoint.py`, `tests/test_empresas_editar.py`,
  `tests/test_tenant_isolation.py`

**Interfaces:**
- Consumes: `Servico` (Task 1).
- Produces (o frontend da Task 5 depende disto):
  - `ServicoIn`:
    - `nome` (1–80);
    - `codigo_tributacao` (`^\d{6}$`);
    - `codigo_tributacao_municipal` (`^\d{3}$` | None);
    - `cnae` (`^\d{7}$` | None);
    - `nbs_code` (`^\d\.\d{4}\.\d{2}\.\d{2}$` | None);
    - `aliquota_iss` (0–100, 2 casas | None);
    - `ibs_cbs_cst` (int | None);
    - `ibs_cbs_classificacao` (int | None);
    - `ibs_cbs_codigo_indicador_operacao` (≤20 | None);
    - `descricao_padrao` (1–2000).
    - Strings vazias viram None nos opcionais.
  - `ServicoOut` = `ServicoIn` + `id`, `padrao`, `ativo`.
  - Rotas:
    - `GET /servicos` → `list[ServicoOut]` (qualquer membro; padrão primeiro, depois por nome);
    - `POST /servicos` → 201. Admin. O primeiro serviço da empresa já nasce `padrao=True`;
    - `PUT /servicos/{id}` → `ServicoIn` + `ativo: bool`. Admin. Inativar o padrão → 422
      `"Escolha outro serviço padrão antes de inativar este"`;
    - `POST /servicos/{id}/padrao` → `ServicoOut`. Admin. Troca na mesma transação; inativo → 422.

- [ ] **Step 1: Write the failing tests** em `tests/test_servicos_endpoint.py`:
  - `test_operador_lista_mas_nao_cria` (403 no POST);
  - `test_primeiro_servico_nasce_padrao`;
  - `test_trocar_padrao_desmarca_anterior`;
  - `test_inativar_padrao_422`;
  - `test_formatos_invalidos_422`, parametrizado com `codigo_tributacao="12345"`,
    `aliquota_iss=150`, `nbs_code="123"`;
  - `test_servico_de_outra_empresa_404` (PUT e padrao).
  - Em `test_tenant_isolation.py`, inclua `/servicos` na varredura existente.
  - Em `test_empresas_editar.py`, remova as asserções dos 9 campos e adicione
    `test_put_empresa_ignora_campos_de_servico` (enviar `codigo_tributacao` não altera o serviço).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** os 3 arquivos mais `tests/test_empresas_endpoint.py` → PASS.
- [ ] **Step 5: Commit** `feat: cadastro de servicos da empresa`

### Task 5: Frontend — página Serviços, Configurações e emissão avulsa

**Files:**
- Create: `frontend/src/api/servicos.ts`, `frontend/src/pages/ServicosPage.tsx`
- Modify:
  - `frontend/src/api/types.ts` (`Servico`, `ServicoForm`; tirar os 9 campos de `EmpresaDetalhe`);
  - `frontend/src/api/empresas.ts`;
  - `frontend/src/App.tsx` (rota `/servicos`);
  - `frontend/src/components/Layout.tsx` (item "Serviços", ícone `Briefcase`, perto de
    "Clientes");
  - `frontend/src/pages/EditarEmpresaPage.tsx` (tirar a seção de serviço e pôr um link "Os dados
    do serviço ficam em Serviços");
  - `frontend/src/pages/EmissaoAvulsaPage.tsx` (seletor de serviço quando houver mais de um, com o
    padrão pré-selecionado; a descrição inicial vem de `descricao_padrao`; envia `servico_id`);
  - `frontend/e2e/fixtures.ts`, `frontend/e2e/visual.spec.ts` (mock de `/servicos` e captura da
    nova página).

**Interfaces:**
- Consumes: as rotas da Task 4 e `EmissaoManualIn.servico_id` (Task 3).
- Produces: em `api/servicos.ts`:
  - `listarServicos(): Promise<Servico[]>`;
  - `criarServico(d: ServicoForm)`;
  - `atualizarServico(id, d: ServicoForm & {ativo: boolean})`;
  - `definirServicoPadrao(id)`.

- [ ] **Step 1: Implement.** `ServicosPage` segue o layout de `ProdutosPage` (lista + painel
  lateral de edição). Para não-admin, os botões de criar e editar ficam ocultos.
- [ ] **Step 2: Run** `cd frontend && npm run build` → sem erro de TS.
- [ ] **Step 3: Run** `cd frontend && npx playwright test` → PASS. Conferir a captura nova em
  `e2e/capturas/`.
- [ ] **Step 4: Commit** `feat: tela de servicos e seletor de servico na emissao avulsa`

### Task 6: Valor unitário exato na NF-e/NFC-e (até 10 casas)

**Files:**
- Modify: `app/models.py` (`ItemEmissaoNfe.valor_unitario` → `Numeric(21, 10)`),
  `nfe_core/nfe.py:534,541`, `app/danfe_nfe.py:73`
- Create: `alembic/versions/<rev>_valor_unitario_10_casas.py` (down_revision = a da Task 1)
- Test: `tests/test_nfe_core_nfe.py`, `tests/test_danfe_nfe.py`, `tests/test_nfe_builder.py`

**Interfaces:**
- Produces: `def formatar_valor_unitario(v: Decimal) -> str` em `nfe_core/nfe.py`. Se `v` tem no
  máximo 4 casas significativas, devolve `f"{v:.4f}"`, para que as notas atuais saiam idênticas.
  Senão, devolve até 10 casas, sem zeros à direita. Usado em `vUnCom` e no `vUnTrib` da linha 541.

- [ ] **Step 1: Write the failing tests**:
  - `test_formatar_valor_unitario`: `6.25`→`"6.2500"`;
    `Decimal("1234.5600000000")`→`"1234.5600"`; `Decimal("1234.5617283951")`→`"1234.5617283951"`.
  - `test_vprod_igual_ao_digitado_com_preco_alto`: item com `quantidade=Decimal("0.0810")` e
    `valor_unitario_override=Decimal("100") / Decimal("0.0810")` arredondado a 10 casas →
    `nfe_data.itens[0].valor_total == Decimal("100.00")`; o XML contém `<vProd>100.00</vProd>` e
    um `vUnCom` com 10 casas que valida no XSD (use o validador de schema já usado em
    `tests/test_nfe_core_schema.py`).
  - DANFE NF-e: com valor unitário de 10 casas, a linha mostra 4 casas
    (`R$ 1234.5679 = R$ 100.00`). Mantenha `:.2f` quando o valor tiver ≤2 casas.
- [ ] **Step 2: Run** os 3 arquivos → FAIL.
- [ ] **Step 3: Implement**, mais a migration (alter type; o downgrade arredonda para 4 casas).
- [ ] **Step 4: Verify migration** como na Task 1, Step 6.
- [ ] **Step 5: Run** os 3 arquivos mais `tests/test_nfe_core_schema.py tests/test_worker_nfe.py` → PASS.
- [ ] **Step 6: Commit** `feat: valor unitario da nf-e com ate 10 casas`

### Task 7: Camada de criação de emissões + idempotência

**Files:**
- Create: `app/criacao_emissoes.py`
- Modify:
  - `app/routers/emissoes.py` (`emitir_manual` delega);
  - `app/routers/emissoes_nfe.py` (`criar_emissao_nfe` delega);
  - `app/models.py` (`chave_idempotencia: Mapped[uuid.UUID | None]` em `Emissao` e `EmissaoNfe`,
    índices únicos parciais `(empresa_id, chave_idempotencia) WHERE chave_idempotencia IS NOT NULL`);
  - nova migration (down_revision = a da Task 6).
- Test: `tests/test_criacao_emissoes.py`, mais os testes atuais de `/manual` e `/emissoes-nfe`
  (precisam continuar verdes sem mudança)

**Interfaces:**
- Consumes: `obter_servico_padrao` (Task 2); `ItemEmissaoNfe.valor_unitario` com 10 casas (Task 6).
- Produces:
  - `class ErroCriacao(Exception)` com `status: int` e `detalhe: str`. Os routers convertem em
    `HTTPException(status, detalhe)`.
  - ```python
    async def criar_emissao_nfse(
        session, *, empresa_id, usuario_id, servico_id: uuid.UUID | None,
        cliente_id: uuid.UUID | None, cpf_cnpj: str | None, nome: str | None, email: str | None,
        descricao: str, valor: Decimal, competencia: date,
        chave_idempotencia: uuid.UUID | None = None,
    ) -> Emissao
    ```
  - ```python
    @dataclass
    class ItemResolvido:
        produto_id: uuid.UUID
        quantidade: Decimal
        valor_unitario: Decimal
        valor_total: Decimal
        cfop: str
        aliquota_interna_destino: Decimal | None = None

    async def criar_emissao_nfe(
        session, *, empresa_id, modelo: int, cliente_id: uuid.UUID | None,
        itens: list[ItemResolvido], natureza_operacao: str, indicador_presenca: int,
        modalidade_frete: int, forma_pagamento: str, informacoes_complementares: str | None,
        chave_idempotencia: uuid.UUID | None = None,
    ) -> EmissaoNfe
    ```
  - `async def resolver_itens_nfe(session, empresa_id, itens: list[ItemEmissaoNfeIn]) -> list[ItemResolvido]`:
    o laço atual de `emissoes_nfe.py:123-165`, movido.
  - Idempotência nas duas funções:
    - Com `chave_idempotencia` presente e já usada na empresa, devolve a linha existente sem
      reservar número.
    - Na corrida, o `IntegrityError` do índice faz rollback e devolve a linha existente.

- [ ] **Step 1: Write the failing tests** em `tests/test_criacao_emissoes.py`:
  - `test_nfse_mesma_chave_devolve_mesma_emissao_e_numero_nao_avanca`;
  - `test_nfe_mesma_chave_devolve_mesma_emissao`;
  - `test_chaves_iguais_em_empresas_diferentes_nao_colidem`;
  - `test_corrida_mesma_chave_cria_uma_so`: duas sessões de `db_session_factory` com
    `asyncio.gather` → 1 linha.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** a migration, os models e a camada. Os routers passam a chamar a camada,
  sem mudar o contrato HTTP.
- [ ] **Step 4: Verify migration** (Task 1, Step 6).
- [ ] **Step 5: Run** `tests/test_criacao_emissoes.py`, `tests/test_emissoes_nfe_endpoint.py` e o
  arquivo do `/manual` → PASS.
- [ ] **Step 6: Commit** `refactor: camada de criacao de emissoes com idempotencia`

### Task 8: Backend da nota simplificada

**Files:**
- Create: `app/emissao_simplificada.py`, `app/routers/emissao_simplificada.py` (registrar em
  `app/main.py`)
- Modify: `app/schemas.py`
- Test: `tests/test_emissao_simplificada.py`, `tests/test_emissao_simplificada_endpoint.py`,
  `tests/test_tenant_isolation.py`

**Interfaces:**
- Consumes: `criar_emissao_nfse`, `criar_emissao_nfe`, `ItemResolvido`, `ErroCriacao` (Task 7);
  `obter_servico_padrao` (Task 2); `montar_dps_data` (Task 2); `montar_nfe_data`;
  `URLS_NFCE_POR_UF` (`nfe_core/webservices.py`).
- Produces:
  - `def calcular_item_por_valor(valor: Decimal, preco: Decimal) -> tuple[Decimal, Decimal]`, que
    devolve `(quantidade, valor_unitario)`:
    `quantidade = (valor/preco).quantize(Decimal("0.0001"), ROUND_HALF_UP)` e
    `valor_unitario = (valor/quantidade).quantize(Decimal("1E-10"), ROUND_HALF_UP)`.
    Se a quantidade der 0, levanta `ValueError("Valor muito baixo para o preço deste item")`.
  - Schemas:
    - `TipoSimplificado = Literal["nfse","nfe","nfce"]`;
    - `ItemOpcaoOut{id, nome, valor_unitario: Decimal|None, unidade: str|None}`;
    - `TipoOpcaoOut{tipo, itens}`;
    - `OpcoesOut{tipos}`;
    - `SimplificadaIn{tipo, item_id, valor (>0, ≤VALOR_MAXIMO, 2 casas), cliente_id|None,
      forma_pagamento: str|None}`;
    - `ConfirmarSimplificadaIn(SimplificadaIn){chave_idempotencia: uuid.UUID}`;
    - `PreviaOut{tipo, item_nome, valor, quantidade|None, unidade|None, valor_unitario|None,
      descricao|None, cliente_nome|None, cfop|None, natureza_operacao|None, forma_pagamento|None,
      competencia|None, erros: list[str]}`;
    - `ConfirmadaOut{tipo, emissao_id, numero, serie, status}`.
  - Funções em `app/emissao_simplificada.py`:
    - `async def opcoes(session, empresa) -> OpcoesOut`;
    - `async def previa(session, empresa, dados: SimplificadaIn, settings) -> PreviaOut`;
    - `async def confirmar(session, empresa, usuario_id, dados: ConfirmarSimplificadaIn, settings) -> ConfirmadaOut`.
  - Rotas (qualquer membro da empresa):
    - `GET /emissao-simplificada/opcoes`;
    - `POST /emissao-simplificada/previa`;
    - `POST /emissao-simplificada/confirmar` → 201.

Regras fixadas pelo spec §4:
- **Quando cada tipo aparece:**
  - `nfse`: ≥1 serviço ativo.
  - `nfe`: `inscricao_estadual`, `crt` e `uf` preenchidos, e ≥1 produto ativo com
    `valor_unitario_padrao` e `eh_substituicao_tributaria=False`.
  - `nfce`: a mesma regra da NF-e, mais `nfce_csc_configurado` e `uf in URLS_NFCE_POR_UF`.
- **Defaults:**
  - NFS-e: `descricao = servico.descricao_padrao`, `competencia` = 1º dia do mês corrente, cliente
    **obrigatório** (sem ele → `erros`).
  - NF-e: natureza "VENDA DE MERCADORIA", indPres **1**, frete 9, CFOP `produto.cfop_padrao`,
    `forma_pagamento` = o default de `EmissaoNfePage` para modelo 55.
  - NFC-e: indPres 1, frete 9, cliente opcional, `forma_pagamento` = o default de
    `EmissaoNfePage` para modelo 65.
  - Leia os dois defaults no `.tsx` e fixe-os como constantes no módulo.
- **Prévia:** ensaio da montagem real, sem gravar nada e sem reservar número.
  - NFS-e: `montar_dps_data(empresa, servico, "99999", 1, DadosEmissao(...))`.
  - NF-e/NFC-e: `montar_nfe_data(..., serie="1", numero=1, ...)`, com `csc` decifrado na NFC-e.
  - `ValueError` (inclui `SemServicoError` e `AliquotaInterestadualInvalida`) vira item de `erros`.
    Não levantar 422 por regra de negócio na prévia; 422 fica só para entrada malformada (pydantic).
- **Confirmar:** refaz a prévia; se houver `erros`, responde 422 com `detail = erros`. Depois chama a
  camada da Task 7 com a `chave_idempotencia`.

- [ ] **Step 1: Write the failing tests** em `tests/test_emissao_simplificada.py` (unidade):
  - `test_calcular_item_por_valor`, parametrizado:
    - `(100, 6.25)` → `(16.0000, 6.2500000000)`;
    - `(100, 120)` → `(0.8333, 120.0048001920)`;
    - `(100, 1234.56)` → `(0.0810, 1234.5679012346)`.
    - Em todos: `round2(q*vu) == valor`.
  - `test_calcular_item_valor_muito_baixo` (`(0.01, 1000)` → ValueError).
- [ ] **Step 2: Write the failing tests** em `tests/test_emissao_simplificada_endpoint.py`:
  - `test_opcoes_so_nfse_quando_empresa_sem_ie`;
  - `test_opcoes_esconde_nfce_fora_de_AP`;
  - `test_opcoes_esconde_produto_sem_preco_e_com_st`;
  - `test_previa_nfse_nao_reserva_numero`;
  - `test_previa_nfse_sem_cliente_traz_erro`;
  - `test_previa_nfe_cliente_sem_endereco_traz_erro_do_builder`;
  - `test_previa_nfe_calcula_quantidade`;
  - `test_confirmar_nfse_cria_emissao_com_servico`;
  - `test_confirmar_nfce_sem_cliente_cria_item_com_vprod_igual_ao_digitado`;
  - `test_confirmar_com_erros_422_sem_criar`;
  - `test_confirmar_mesma_chave_duas_vezes_uma_emissao` (Review Focus 2);
  - `test_confirmar_servico_inativo_422` e `test_confirmar_produto_inativo_422` (Review Focus 3);
  - `test_valor_invalido_422`, parametrizado com `0`, `-1`, `10.001` e `VALOR_MAXIMO+1`
    (Review Focus 4);
  - `test_preco_alterado_entre_previa_e_confirmar_mantem_total` (Review Focus 5);
  - `test_empresa_sem_servico_confirmar_nfse_422` (Review Focus 1).
  - Em `test_tenant_isolation.py`: `item_id` e `cliente_id` de outra empresa → 404 na prévia e no
    confirmar.
- [ ] **Step 3: Run** os 3 arquivos → FAIL.
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** os 3 arquivos → PASS.
- [ ] **Step 6: Commit** `feat: api da nota simplificada para nfs-e, nf-e e nfc-e`

### Task 9: Frontend da nota simplificada

**Files:**
- Create: `frontend/src/api/emissaoSimplificada.ts`, `frontend/src/pages/NotaSimplificadaPage.tsx`
- Modify:
  - `frontend/src/api/types.ts`;
  - `frontend/src/App.tsx` (rota `/nota-simplificada`);
  - `frontend/src/components/Layout.tsx`: item "Emitir nota", ícone `Zap`, primeiro do grupo
    depois de "Painel", termos "rapida simplificada nova nota cupom";
  - `frontend/e2e/fixtures.ts` e `frontend/e2e/visual.spec.ts`.

**Interfaces:**
- Consumes: as rotas e os schemas da Task 8; `listarClientes` e `criarCliente` (`api/clientes.ts`).
- Produces: em `api/emissaoSimplificada.ts`:
  - `obterOpcoes()`;
  - `previaSimplificada(d)`;
  - `confirmarSimplificada(d)`.

Comportamento (spec §5):
- Etapas `tipo → item → valor → cliente → conferir → fim`. Pular "tipo" quando houver 1 tipo, e
  "item" quando o tipo tiver 1 item. O botão Voltar respeita as etapas puladas.
- **Valor:** `inputMode="decimal"`, aceita vírgula.
- **Cliente:**
  - busca com o `ComboBox` existente;
  - cadastro rápido inline no mesmo molde da `EmissaoAvulsaPage` (`mostrarNovoCliente`);
  - na NFC-e, botão "Consumidor não identificado" (`cliente_id: null`).
- **Conferir:**
  - chama `previa` e mostra o resumo;
  - na NF-e/NFC-e, um seletor de forma de pagamento com as mesmas opções da `EmissaoNfePage`;
  - os `erros` aparecem numa faixa de alerta. Quando o erro fala do cliente, há um link para
    `/clientes`;
  - "Confirmar e emitir" fica desabilitado se houver erros ou durante o envio.
- **Idempotência:** `chave_idempotencia = crypto.randomUUID()`, gerada ao entrar em "conferir" e
  mantida em novas tentativas da mesma nota.
- **Fim:** mostra número e status, com "Emitir outra" (reinicia e gera chave nova) e "Ver nota"
  (`/emissoes` ou `/notas-nfe`).
- Coluna única, botões largos e estilos existentes; nada de CSS novo além do necessário.

- [ ] **Step 1: Implement.**
- [ ] **Step 2: Run** `cd frontend && npm run build` → sem erro.
- [ ] **Step 3: Adicione capturas** em `visual.spec.ts`: empresa com 3 tipos (etapa tipo), etapa
  conferir com erro e etapa conferir ok, nos viewports desktop e 390×844.
- [ ] **Step 4: Run** `cd frontend && npx playwright test` → PASS.
- [ ] **Step 5: Commit** `feat: tela de nota simplificada`

### Fechamento da Fase 1

- [ ] Rodar a suíte completa `pytest -q`, sozinha (~11 min) → tudo verde.
- [ ] Rodar `cd frontend && npx playwright test` → verde.
- [ ] Atualizar `docs/BACKLOG.md`: os itens 1 e 2 ficam como feitos, e o WhatsApp e a Fase 2 ficam
  pendentes. Commit `docs: atualiza backlog`.

---

## Fase 2 (deploy posterior — não executar junto da Fase 1)

### Task 10: Remover os campos de serviço da `empresas`

**Files:**
- Create: migration `<rev>_remove_campos_servico_de_empresas.py`
- Modify: `app/models.py` (remover os 9 atributos de `Empresa`), `scripts/criar_empresa.py`,
  `app/routers/empresas.py` (`criar_empresa_via_api` passa os campos direto ao serviço),
  `tests/apoio.py` (`criar_servico` deixa de copiar da empresa e passa a usar defaults fixos
  `codigo_tributacao="140106"`, `descricao_padrao="Lavagem de roupa"`), e os 17 arquivos de teste
  que fazem `Empresa(codigo_tributacao=…)`: listá-los com
  `grep -l "codigo_tributacao\|descricao_servico_padrao" tests/*.py`.

- [ ] **Step 1:** Remova os atributos e rode `pytest -q` → anote as falhas.
- [ ] **Step 2:** Corrija os testes: tire os kwargs de `Empresa(...)` e passe-os para
  `criar_servico`/`Servico(...)` quando o teste dependia deles.
- [ ] **Step 3: Migration:**
  - upgrade: drop das 9 colunas;
  - downgrade: recria as colunas como nullable, copia do serviço padrão e reaplica `NOT NULL` em
    `codigo_tributacao` e `descricao_servico_padrao`.
  - Verificar como na Task 1, Step 6.
- [ ] **Step 4:** Rode `pytest -q` sozinho → verde.
- [ ] **Step 5: Commit** `refactor: remove da empresa os campos que foram para servicos`
