# Configurações separadas de NF-e e NFC-e — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** design aguardando aprovação do usuário — não executar antes.

**Goal:** ambiente próprio para NF-e e NFC-e e seções separadas em Configurações (NFS-e, NF-e, NFC-e e emitente comum).

**Architecture:** duas colunas novas na `empresas` (`ambiente_nfe`, `ambiente_nfce`), preenchidas pela migração com o `ambiente` atual; uma função única decide o ambiente de uma nota nova pelo modelo; telas reorganizadas sem mudar regras de numeração/CSC já existentes.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, pytest; React + TypeScript, Playwright CLI.

**Spec:** `docs/superpowers/specs/2026-12-11-config-nfe-nfce-separadas-design.md`

## Global Constraints

- `empresas.ambiente` continua existindo e passa a ser o ambiente da NFS-e (nenhuma mudança para quem só emite NFS-e).
- Migração preenche `ambiente_nfe` e `ambiente_nfce` com o valor atual de `ambiente`; colunas `String(20)` NOT NULL.
- Nota já montada usa o ambiente gravado nela (`EmissaoNfe.ambiente`), nunca o da empresa (regra existente, não muda).
- Migração com `down_revision` = revisão da migração de rascunhos (`f1a2b3c4d5e6`) se aquele plano já estiver no branch; senão `e5c2a7b9d436`.
- Commits em conventional commits com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; Playwright via build + preview.

## Review Focus

1. Empresa em produção na NF-e e homologação na NFC-e → NFC-e nova sai com tpAmb=2 e NF-e nova com tpAmb=1. (Task 1)
2. Trocar o ambiente da NFC-e com NFC-e pendente já montada → a pendente continua no ambiente gravado nela. (Task 1, teste existente de ambiente congelado deve seguir verde)
3. Cliente antigo do frontend que não envia `ambiente_nfe`/`ambiente_nfce` no PUT → valores atuais mantidos. (Task 2)
4. Testar conexão da NFC-e numa UF sem NFC-e configurada → mensagem clara, sem erro 500. (Task 2)
5. Selo do topo com ambientes iguais mostra um só valor; com mistura mostra "Ambientes mistos". (Task 3)

---

### Task 1: Colunas e escolha do ambiente por modelo

**Files:**
- Modify: `app/models.py` (`Empresa.ambiente_nfe`, `Empresa.ambiente_nfce`; método `ambiente_do_modelo`)
- Create: `alembic/versions/0a9b8c7d6e5f_ambiente_por_modelo.py`
- Modify: `app/worker.py` (primeira montagem em `processar_uma_pendente_nfe`, hoje `AmbienteEnum(empresa.ambiente)`), `app/adapters/nfe_builder.py` (`montar_nfe_data` sem `ambiente`)
- Test: `tests/test_ambiente_por_modelo.py`; Modify: `tests/apoio.py` se `criar_empresa_titular` precisar dos campos

**Interfaces:**
- Produces: `Empresa.ambiente_do_modelo(modelo: int) -> AmbienteEnum` (65 → `ambiente_nfce`, demais → `ambiente_nfe`).

- [ ] **Step 1: Testes que falham:**
  - `test_ambiente_do_modelo_escolhe_a_coluna_certa`.
  - `test_nfce_nova_usa_o_ambiente_da_nfce` (worker com `SefazClient` mockado como em `tests/test_worker_nfce.py`; empresa `ambiente_nfe="producao"`, `ambiente_nfce="homologacao"` → `emissao.ambiente == "homologacao"` e tpAmb 2 no XML).
  - `test_nfe_nova_usa_o_ambiente_da_nfe` (o inverso).
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar** colunas, método e os dois pontos de uso.
- [ ] **Step 4: Migração** `0a9b8c7d6e5f`: `add_column` com `server_default` temporário, `UPDATE empresas SET ambiente_nfe = ambiente, ambiente_nfce = ambiente`, remover o default; downgrade dropa. Verificar upgrade → downgrade → upgrade num banco descartável.
- [ ] **Step 5: Rodar** os testes novos + `tests/test_worker_nfe.py tests/test_worker_nfce.py` → PASS.
- [ ] **Step 6: Commit** `feat: ambiente proprio para NF-e e NFC-e`.

### Task 2: API de configurações e teste de conexão por modelo

**Files:**
- Modify: `app/routers/empresas.py` (`PUT /empresas/mim`: `ambiente_nfe`, `ambiente_nfce` em `Form(None)`), `app/schemas.py` (`EmpresaDetalheOut` e `EmpresaAtivaOut` com os dois campos e `emite_nfse`)
- Modify: `app/routers/emissoes_nfe.py` (`GET /sefaz/status?modelo=55|65`)
- Test: `tests/test_ambiente_por_modelo.py`

**Interfaces:**
- Produces: `GET /api/empresas/mim` e `/api/empresas/ativa` com `ambiente_nfe`, `ambiente_nfce` (e `/ativa` também `emite_nfse`); `StatusSefazOut` inalterado, com `ambiente` do modelo pedido.

- [ ] **Step 1: Testes que falham:**
  - `test_put_grava_ambientes_por_modelo` e `test_put_sem_os_campos_mantem_os_atuais`; valor fora de `homologacao|producao` → 422.
  - `test_status_da_nfce_usa_servidor_e_ambiente_da_nfce` (monkeypatch de `SefazClient.status_servico` capturando `modelo=65` e o ambiente).
  - `test_status_da_nfce_em_uf_sem_nfce_devolve_mensagem` (UF "MG" → `em_operacao=False` com texto contendo "NFC-e", status 200).
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar** + `tests/test_empresas_editar.py tests/test_emissoes_nfe_endpoint.py` → PASS.
- [ ] **Step 5: Commit** `feat: configuracoes e teste de conexao por modelo de nota`.

### Task 3: Telas

**Files:**
- Modify: `frontend/src/pages/EditarEmpresaPage.tsx` (seções e abas: Identificação, Endereço, Tributação, Reforma, **NFS-e**, **Emitente NF-e/NFC-e**, **NF-e**, **NFC-e**, Provedor, Certificado)
- Modify: `frontend/src/api/empresas.ts`, `frontend/src/api/types.ts`, `frontend/src/api/emissoesNfe.ts` (`testarConexaoSefaz(modelo: 55|65)`)
- Modify: `frontend/src/pages/EmissaoNfePage.tsx` (selo do ambiente do modelo)
- Modify: `frontend/src/components/Layout.tsx` (selo do topo)
- Modify: `frontend/e2e/visual.spec.ts`, `frontend/e2e/fixtures.ts`

- [ ] **Step 1: e2e que falham:**
  - `configuracoes tem ambiente proprio na NF-e e na NFC-e`: `#ambiente_nfe` e `#ambiente_nfce` com os valores do fixture; salvar envia os dois no FormData.
  - `testar conexao da NFC-e chama modelo 65`: botão na seção NFC-e → request com `?modelo=65`.
  - `emitir nfce mostra selo de homologacao` quando `ambiente_nfce = "homologacao"`.
  - `selo do topo mostra ambientes mistos` quando diferem; um só valor quando iguais.
  - Capturas `configuracoes-nfe`, `configuracoes-nfce`.
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar.** Texto do ambiente da NFS-e deixa de dizer "vale para NFS-e e NF-e". Selo da emissão: "Homologação — sem valor fiscal" em destaque, "Produção" discreto.
- [ ] **Step 4: Rodar** `npx playwright test` (tudo) → PASS; conferir capturas.
- [ ] **Step 5: Commit** `feat: secoes separadas de NF-e e NFC-e nas configuracoes`.

### Task 4: Verificação final

- [ ] `python -m pytest -q -p no:cacheprovider` sozinho → verde; `npx tsc --noEmit -p .` e `npx playwright test` → verde. Fast-forward no `master`; push só com pedido explícito.
