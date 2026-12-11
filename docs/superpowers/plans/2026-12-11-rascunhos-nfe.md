# Rascunhos das telas Emitir NF-e/NFC-e — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** salvar automaticamente no navegador o preenchimento das telas Emitir NF-e/NFC-e e permitir salvar rascunhos no servidor, listados em Notas NF-e.

**Architecture:** tabela `rascunhos_nfe` com CRUD em `/api/rascunhos-nfe` (conteúdo JSON opaco ao backend); emissão com `rascunho_id` apaga o rascunho no mesmo commit e recusa (409) rascunho inexistente. No frontend, um hook `useRascunhoNfe` concentra localStorage + sincronização com o servidor; `EmissaoNfePage` e `NotasNfePage` só o consomem.

**Tech Stack:** FastAPI, SQLAlchemy async (JSONB do Postgres), Alembic, pytest; React + TypeScript, Playwright CLI (build + preview).

**Spec:** `docs/superpowers/specs/2026-12-11-rascunhos-nfe-design.md`

## Global Constraints

- Escopo: só NF-e (modelo 55) e NFC-e (modelo 65). Nota avulsa (NFS-e) fora.
- Rascunho nunca reserva número de nota.
- `dados` até 64 KB e precisa ser objeto JSON; o backend não valida o conteúdo.
- `resumo` até 120 caracteres.
- Salvamento local ~2 s após a última alteração; sincronização com servidor a cada ~30 s quando houve alteração.
- Chaves locais: `nfe.rascunho.<empresa_id>.<usuario_id>.<modelo>.novo` e `nfe.rascunho.<empresa_id>.<usuario_id>.<modelo>.<rascunho_id>`, valor `{ salvo_em, dados }`.
- Toda rota filtra pela empresa ativa; rascunho de outra empresa = 404.
- Migração com `down_revision = "e5c2a7b9d436"`.
- Commits em conventional commits terminando com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; Playwright sempre via build + preview (`npx playwright test`).

## Review Focus

1. Emitir duas vezes a partir do mesmo rascunho (resposta perdida, duplo clique) → a segunda recebe 409, nunca duas notas. (Task 2)
2. Rascunho excluído por outro usuário enquanto a tela está aberta → sincronização recebe 404 e a tela oferece Descartar / Salvar como novo, sem recriar sozinha. (Task 4)
3. Navegador sem localStorage (modo privado/cota) → a tela continua funcionando, só sem salvamento local. (Task 3)
4. Rascunho com produto/cliente que foi inativado ou excluído depois → abre normalmente; a emissão recusa com a mensagem que já existe. (Task 4, e2e)
5. Usuário operador (não admin) → pode criar, ver e excluir rascunhos da empresa. (Task 1)

---

### Task 1: Tabela e API de rascunhos

**Files:**
- Modify: `app/models.py` (classe `RascunhoNfe`)
- Create: `alembic/versions/f1a2b3c4d5e6_rascunhos_nfe.py`
- Modify: `app/schemas.py` (`RascunhoNfeIn`, `RascunhoNfeResumoOut`, `RascunhoNfeOut`)
- Create: `app/routers/rascunhos_nfe.py`; Modify: `app/main.py` (include_router)
- Test: `tests/test_rascunhos_nfe.py`; Modify: `tests/test_main_rotas_registradas.py`

**Interfaces:**
- Produces:
  - `RascunhoNfe` (`__tablename__ = "rascunhos_nfe"`): `id: UUID`, `empresa_id: UUID` FK empresas, `modelo: int`, `dados: dict` (JSONB), `resumo: str` (String 120), `criado_por_id` / `atualizado_por_id: UUID` FK usuarios, `criado_em` / `atualizado_em: datetime` (tz).
  - `RascunhoNfeIn`: `modelo: int` (55|65), `dados: dict`, `resumo: str` (1–120). Validador recusa `dados` cujo `json.dumps` passe de 65536 bytes.
  - `RascunhoNfeResumoOut`: `id, modelo, resumo, atualizado_em, atualizado_por_email: str`.
  - `RascunhoNfeOut`: os campos acima + `dados: dict`.
  - Rotas (prefixo `/rascunhos-nfe`, dependência `get_empresa_ativa`): `GET ""?modelo=` → `list[RascunhoNfeResumoOut]` ordenado por `atualizado_em desc`; `GET /{id}` → `RascunhoNfeOut`; `POST ""` 201 → `RascunhoNfeOut`; `PUT /{id}` → `RascunhoNfeOut` (não muda `modelo`); `DELETE /{id}` 204.

- [ ] **Step 1: Testes que falham** em `tests/test_rascunhos_nfe.py` (helpers `criar_empresa_e_token` de `tests/apoio.py` e `_requisitar` de `tests/test_emissoes_nfe_endpoint.py`):
  - `test_criar_ler_atualizar_e_excluir_rascunho`: POST `{modelo: 65, dados: {"itens": []}, resumo: "NFC-e · 0 itens"}` → 201; GET /{id} devolve os mesmos `dados`; PUT troca `dados`/`resumo` e `atualizado_em` aumenta; DELETE → 204; GET /{id} → 404.
  - `test_lista_filtra_por_modelo_e_traz_quem_salvou`: dois rascunhos (55 e 65); `GET ?modelo=65` devolve 1 item com `atualizado_por_email == "op@teste.com"` e sem chave `dados`.
  - `test_rascunho_de_outra_empresa_e_404` (GET, PUT, DELETE) e não aparece na lista.
  - `test_operador_pode_usar_rascunhos` (token de `PapelUsuario.operador`).
  - `test_dados_acima_de_64kb_e_modelo_invalido_sao_recusados` → 422 para `{"x": "a" * 70000}` e `modelo: 1`.
  - Em `test_main_rotas_registradas.py`, acrescentar `"/api/rascunhos-nfe"` e `"/api/rascunhos-nfe/{rascunho_id}"`.
- [ ] **Step 2: Rodar** `python -m pytest tests/test_rascunhos_nfe.py -q -p no:cacheprovider` → FAIL (import/404).
- [ ] **Step 3: Implementar** model, schemas, router e `include_router(rascunhos_nfe.router, prefix="/api")`. `atualizado_por_email` vem de join com `usuarios`.
- [ ] **Step 4: Migração** `f1a2b3c4d5e6` (`down_revision = "e5c2a7b9d436"`): cria `rascunhos_nfe` com índice em `(empresa_id, modelo)`; downgrade dropa. Verificar num banco descartável do pgserver de testes: upgrade head → downgrade -1 → upgrade head, sem erro.
- [ ] **Step 5: Rodar** os testes do Step 1 e `tests/test_main_rotas_registradas.py` → PASS.
- [ ] **Step 6: Commit** `feat: rascunhos de NF-e e NFC-e no servidor`.

### Task 2: Emissão a partir de rascunho

**Files:**
- Modify: `app/schemas.py` (`EmissaoNfeIn.rascunho_id: uuid.UUID | None = None`)
- Modify: `app/routers/emissoes_nfe.py` (`criar_emissao_nfe`)
- Test: `tests/test_rascunhos_nfe.py`

**Interfaces:**
- Consumes: `RascunhoNfe` (Task 1).
- Produces: `POST /api/emissoes-nfe` com `rascunho_id` apaga o rascunho no mesmo `commit` da emissão; `rascunho_id` inexistente na empresa → 409 com `detail` contendo "rascunho" e "Notas NF-e", **antes** de reservar número.

- [ ] **Step 1: Testes que falham:**
  - `test_emitir_com_rascunho_apaga_o_rascunho`: cria rascunho + emissão (modelo 55, cliente e produto como em `tests/test_emissoes_nfe_endpoint.py`) com `rascunho_id` → 201; GET do rascunho → 404.
  - `test_emitir_duas_vezes_do_mesmo_rascunho_da_409_e_nao_cria_segunda_nota`: a 2ª chamada → 409; só 1 `EmissaoNfe` no banco; `proximo_numero_nfe` avançou só 1.
  - `test_rascunho_de_outra_empresa_na_emissao_da_409`.
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar**: buscar o rascunho (`empresa_id` da sessão) no começo de `criar_emissao_nfe`; `session.delete` antes do `commit` existente.
- [ ] **Step 4: Rodar** `tests/test_rascunhos_nfe.py tests/test_emissoes_nfe_endpoint.py tests/test_emissoes_nfce_endpoint.py` → PASS.
- [ ] **Step 5: Commit** `feat: emitir a partir de rascunho apaga o rascunho e recusa reenvio`.

### Task 3: Hook de salvamento local e sincronização

**Files:**
- Create: `frontend/src/api/rascunhosNfe.ts`
- Create: `frontend/src/lib/rascunhoLocal.ts`
- Create: `frontend/src/hooks/useRascunhoNfe.ts`
- Modify: `frontend/src/api/types.ts` (`RascunhoNfeResumo`, `RascunhoNfe`)

**Interfaces:**
- Consumes: rotas da Task 1; `useAuth().payload` (`sub` = id do usuário, `empresa_id`).
- Produces:
  - `api/rascunhosNfe.ts`: `listarRascunhosNfe(modelo?: 55|65): Promise<RascunhoNfeResumo[]>`, `obterRascunhoNfe(id): Promise<RascunhoNfe>`, `criarRascunhoNfe(modelo, dados, resumo)`, `atualizarRascunhoNfe(id, dados, resumo)`, `excluirRascunhoNfe(id): Promise<void>`. Erros HTTP propagam como hoje (`apiFetch`), com o status acessível para detectar 404.
  - `lib/rascunhoLocal.ts`: `chaveRascunho(empresaId, usuarioId, modelo, rascunhoId | "novo"): string`, `lerLocal(chave): { salvo_em: string; dados: DadosFormNfe } | null`, `gravarLocal(chave, dados): void`, `apagarLocal(chave): void`. Toda função engole exceção de localStorage indisponível (Review Focus 3).
  - `DadosFormNfe` (em `types.ts`): `{ cliente_id: string | null; itens: DadosItemNfe[]; natureza_operacao: string; indicador_presenca: number; modalidade_frete: number; forma_pagamento: string; informacoes_complementares: string }`.
  - `useRascunhoNfe(modelo: 55|65, rascunhoIdInicial: string | null)` devolve `{ estado: "livre" | "salvo" | "pendente" | "sumiu"; rascunhoId: string | null; salvoEm: Date | null; registrar(dados: DadosFormNfe, resumo: string): void; salvarNoServidor(): Promise<void>; salvarComoNovo(): Promise<void>; descartarLocal(): void; encerrar(): void }`. `registrar` agenda gravação local (2 s) e marca alteração; se `rascunhoId` existe, um intervalo de 30 s faz PUT quando houver alteração; PUT/GET com 404 → `estado = "sumiu"` e para a sincronização; `encerrar()` cancela timers (chamado antes de emitir); `salvarNoServidor` faz POST na primeira vez e move a cópia `.novo` para a chave do id criado.
  - Carga inicial: `carregar(): Promise<{ dados: DadosFormNfe; origem: "servidor" | "local_mais_novo" } | null>` — com `rascunhoIdInicial`, busca no servidor e, se a cópia local daquele id tiver `salvo_em` maior que `atualizado_em`, devolve a local com `origem = "local_mais_novo"` (a tela mostra "com alterações deste computador ainda não enviadas"); 404 → `estado = "sumiu"` e devolve a cópia local se houver. Sem `rascunhoIdInicial`, devolve `null` (a faixa da cópia `.novo` é decidida pela tela via `lerLocal`).

- [ ] **Step 1:** Implementar `rascunhoLocal.ts` e `rascunhosNfe.ts`.
- [ ] **Step 2:** Implementar o hook.
- [ ] **Step 3:** `npx tsc --noEmit -p .` em `frontend/` → sem erros.
- [ ] **Step 4: Commit** `feat: salvamento local e sincronizacao de rascunhos de NF-e`.

(A cobertura de comportamento do hook é o e2e da Task 4, que exercita a tela real.)

### Task 4: Telas — emissão com rascunho e aba Rascunhos

**Files:**
- Modify: `frontend/src/pages/EmissaoNfePage.tsx`
- Modify: `frontend/src/pages/NotasNfePage.tsx` (aba Rascunhos)
- Modify: `frontend/src/api/emissoesNfe.ts` (`DadosEmissaoNfe.rascunho_id?: string | null`, enviado no POST)
- Modify: `frontend/e2e/visual.spec.ts`, `frontend/e2e/fixtures.ts` (mocks de `/api/rascunhos-nfe`)

**Interfaces:**
- Consumes: `useRascunhoNfe`, `listarRascunhosNfe`, `excluirRascunhoNfe`, `chaveRascunho`/`apagarLocal` (Task 3).

- [ ] **Step 1: Testes e2e que falham** em `visual.spec.ts`:
  - `rascunho local volta depois de recarregar`: em `/emitir-nfce`, escolher produto e quantidade 3; esperar 2,5 s; `page.reload()`; aparece "Você tem uma nota não emitida"; clicar Continuar; quantidade = "3".
  - `descartar limpa o rascunho local`: mesmo cenário, clicar Descartar; após reload a faixa não aparece.
  - `salvar rascunho chama o servidor e mostra a hora`: clicar "Salvar rascunho" → mock do POST recebe `modelo: 65`; texto "Rascunho salvo às" visível.
  - `aba Rascunhos lista e continua`: em `/notas-nfe`, aba Rascunhos mostra o resumo do mock; Continuar navega para `/emitir-nfce?rascunho=r1` com os dados do mock carregados.
  - `alteracao local mais nova vence a do servidor`: localStorage com a chave do rascunho `r1` e `salvo_em` posterior ao `atualizado_em` do mock → tela mostra os dados locais e o aviso "ainda não enviadas".
  - `rascunho que sumiu oferece salvar como novo`: abrir `/emitir-nfe?rascunho=r404` com mock 404 → texto "foi emitido ou excluído por outra pessoa" e botões Descartar / Salvar como novo.
  - `emitir com rascunho envia rascunho_id e 409 avisa`: mock do POST `/api/emissoes-nfe` devolve 409 → mensagem com "Notas NF-e" visível.
  - Captura `emitir-nfce-rascunho` (faixa visível) e `notas-nfe-rascunhos`.
- [ ] **Step 2: Rodar** `npx playwright test -g "rascunho"` → FAIL.
- [ ] **Step 3: EmissaoNfePage**: lê `?rascunho=`; monta `DadosFormNfe` do estado atual e chama `registrar` a cada mudança (resumo: `"<NF-e|NFC-e> · <n> item(ns) · <total em R$>"`); faixa de nota não emitida (cópia `.novo`, Continuar/Descartar); faixa de "sumiu" (Descartar / Salvar como novo); botão **Salvar rascunho** ao lado de Emitir com "Rascunho salvo às HH:MM" / "salvo neste computador — não sincronizado"; ao emitir: `encerrar()`, envia `rascunho_id`, no sucesso apaga a cópia local; no 409 mostra o `detail` da API e zera o vínculo.
- [ ] **Step 4: NotasNfePage**: aba **Rascunhos** (fora do filtro por status), tabela com Tipo, Resumo, Salvo por, Quando, ações Continuar (`/emitir-nfe` ou `/emitir-nfce` + `?rascunho=id`) e Excluir (confirmação; DELETE + `apagarLocal` da chave daquele rascunho).
- [ ] **Step 5: Rodar** `npx playwright test` (tudo) → PASS; conferir as duas capturas.
- [ ] **Step 6: Commit** `feat: rascunhos nas telas Emitir NF-e e NFC-e e aba Rascunhos`.

### Task 5: Verificação final

- [ ] **Step 1:** `python -m pytest -q -p no:cacheprovider` (suíte toda, sozinha) → verde.
- [ ] **Step 2:** `npx tsc --noEmit -p .` e `npx playwright test` em `frontend/` → verde.
- [ ] **Step 3:** Levar ao `master` só por fast-forward; push só com pedido explícito do usuário.
